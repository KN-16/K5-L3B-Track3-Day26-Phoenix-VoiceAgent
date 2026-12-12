"""Tool (function calling) mà LLM được phép gọi.

Logic tool viết thuần Python (``search_knowledge``) để test offline; phần adapter
cho Pipecat (``knowledge_tool_schema`` + ``make_knowledge_handler``) chỉ là lớp mỏng.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, Any

from loguru import logger

from .config import AgentConfig
from .knowledge import KnowledgeBase
from .schedule import (
    MAX_EVENTS,
    AcademicSchedule,
    describe_now,
    describe_period,
    format_date_vi,
    is_generic_topic,
    parse_date,
)

if TYPE_CHECKING:
    from .transcript import TranscriptLogger

SEARCH_KNOWLEDGE = "search_knowledge"
# Bài nâng cao B: tool thứ hai đọc dữ liệu thay đổi theo thời gian (knowledge/schedule.json).
GET_ACADEMIC_SCHEDULE = "get_academic_schedule"
GET_CURRENT_TIME = "get_current_time"


def search_knowledge(kb: KnowledgeBase, cfg: AgentConfig, query: str) -> dict[str, Any]:
    """Kết quả trả cho LLM. Luôn có ``found``; khi found=false không có dữ liệu để bịa."""
    query = (query or "").strip()
    if not query:
        return {"found": False, "reason": "empty_query", "results": []}
    hits = kb.search(query, top_k=cfg.kb_top_k, min_score=cfg.kb_min_score)
    return {
        "found": bool(hits),
        "query": query,
        "results": [h.as_dict() for h in hits],
    }


def knowledge_tool_schema():
    from pipecat.adapters.llm.schemas.function_schema import FunctionSchema

    return FunctionSchema(
        name=SEARCH_KNOWLEDGE,
        description=(
            "Tìm câu trả lời trong tài liệu nội bộ. Gọi tool này cho mọi câu hỏi kiến thức "
            "trước khi trả lời."
        ),
        properties={
            "query": {
                "type": "string",
                "description": "Câu hỏi của người dùng, viết lại ngắn gọn, đủ từ khoá.",
            }
        },
        required=["query"],
    )


def make_knowledge_handler(
    kb: KnowledgeBase, cfg: AgentConfig, transcript: TranscriptLogger | None = None
):
    async def handler(params) -> None:
        query = str(params.arguments.get("query", ""))
        # Chế độ embedding gọi mạng: chạy trong thread để không chặn event loop âm thanh.
        result = await asyncio.to_thread(search_knowledge, kb, cfg, query)
        logger.info(
            "tool={} query={!r} found={} top_score={}",
            SEARCH_KNOWLEDGE,
            query,
            result["found"],
            result["results"][0]["score"] if result["results"] else None,
        )
        top = result["results"][0] if result["results"] else {}
        _log_tool_call(
            transcript,
            SEARCH_KNOWLEDGE,
            {"query": query},
            result["found"],
            top_question=top.get("question"),
            top_score=top.get("score"),
        )
        await params.result_callback(result)

    return handler


# ------------------------------------------------------- bài nâng cao B: tool thứ hai
def get_current_time(schedule: AcademicSchedule, now: datetime | None = None) -> dict[str, Any]:
    """Ngày giờ hiện tại theo giờ của trường (lấy từ ``utc_offset_hours`` của lịch)."""
    return {"found": True, "now": describe_now(now or schedule.now())}


def get_academic_schedule(
    schedule: AcademicSchedule, topic: str = "", date: str = "", now: datetime | None = None
) -> dict[str, Any]:
    """Tra mốc học vụ theo chủ đề và/hoặc theo ngày; không có chủ đề cụ thể thì trả mốc sắp tới.

    Luôn kèm ``now`` để LLM trả lời được "hôm nay", "còn mấy ngày". ``found=false`` nghĩa là
    lịch không có thông tin đó, LLM không được tự đoán ngày.
    """
    now = now or schedule.now()
    today = now.date()
    topic, date = (topic or "").strip(), (date or "").strip()
    result: dict[str, Any] = {"now": describe_now(now), "topic": topic, "date": date}
    # Hỏi giờ tiếp sinh viên của phòng ban: tính sẵn đang làm việc hay nghỉ, khi nào mở lại.
    offices = schedule.find_offices(topic) if topic else []
    if offices:
        topic = schedule.without_office_words(topic)  # phần còn lại mới dùng để tìm mốc

    def done(events, found: bool | None = None, office_day=None, **extra) -> dict[str, Any]:
        found = bool(events) if found is None else found
        if offices:
            extra["offices"] = [schedule.office_dict(o, now, office_day) for o in offices]
            found = True
        payload = [e.as_dict(today) for e in events[:MAX_EVENTS]]
        return {**result, "found": found, "events": payload, **extra}

    if date:
        try:
            day = parse_date(date, today)
        except ValueError:
            return {**result, "found": False, "events": [], "reason": "invalid_date"}
        # Trả lại ngày đã hiểu (kèm thứ) để LLM đọc đúng và biết tool đã chọn năm nào.
        asked = format_date_vi(day)
        if not schedule.covers(day):
            coverage = describe_period(schedule.first_day, schedule.last_day)
            message = f"Lịch học vụ chỉ có các mốc {coverage}."
            return done([], reason="out_of_range", day=asked, message=message, office_day=day)
        events = schedule.on(day)
        extra: dict[str, Any] = {}
        if topic and not is_generic_topic(topic):
            topic_events = schedule.find(topic)
            matched = {id(e) for e in topic_events}
            events = [e for e in events if id(e) in matched]
            # Hỏi "còn mấy ngày nữa là hết hạn đăng ký" LLM vẫn hay gửi date="hôm nay" (gặp ở
            # CP4): ngày đó không có mốc này thì trả kèm ngày thật của mốc, để LLM không nói
            # "không có".
            if not events and topic_events:
                extra["other_days"] = [e.as_dict(today) for e in topic_events[:MAX_EVENTS]]
        # Ngày nằm trong lịch mà không có mốc nào cũng là câu trả lời đúng, không phải "không biết".
        message = "" if events or offices else "Không có mốc học vụ nào."
        if "other_days" in extra:
            message = "Ngày này không có mốc đó; ngày diễn ra của mốc đó nằm ở other_days."
        return done(events, found=True, day=asked, message=message, office_day=day, **extra)
    events = schedule.find(topic) if topic else []
    if events or offices:
        return done(events)
    # Không nêu chủ đề cụ thể ("lịch học vụ sắp tới") thì trả các mốc sắp tới.
    if is_generic_topic(topic):
        events = schedule.upcoming(today)
        return done(events) if events else done([], reason="no_upcoming")
    return done([], reason="no_match")


def schedule_tool_schema():
    from pipecat.adapters.llm.schemas.function_schema import FunctionSchema

    return FunctionSchema(
        name=GET_ACADEMIC_SCHEDULE,
        description=(
            "Tra lịch học vụ có ngày cụ thể: mở cổng đăng ký học phần, thêm đổi lớp, hạn rút "
            "học phần, hạn đóng học phí, lịch thi cuối kỳ, công bố điểm, phúc khảo, xét học bổng, "
            "xét tốt nghiệp, nghỉ lễ Tết. Dùng cho câu hỏi khi nào, hạn chót, ngày nào, còn mấy "
            "ngày, sắp tới có mốc gì. Cũng trả giờ tiếp sinh viên của Phòng Đào tạo, Phòng Công "
            "tác Sinh viên (bây giờ hoặc ngày đó có làm việc không). Kết quả có kèm ngày hôm nay."
        ),
        properties={
            "topic": {
                "type": "string",
                "description": "Chủ đề cần tra, ví dụ 'đóng học phí', 'thi cuối kỳ', "
                "'phòng đào tạo'. Để trống để lấy các mốc sắp tới.",
            },
            "date": {
                "type": "string",
                "description": "Ngày cần tra: YYYY-MM-DD; người dùng không nói năm thì gửi "
                "DD/MM (tool tự chọn năm), hoặc 'hôm nay', 'ngày mai'. Để trống nếu không hỏi "
                "ngày cụ thể, kể cả khi hỏi khi nào hay còn mấy ngày nữa.",
            },
        },
        required=[],
    )


def current_time_tool_schema():
    from pipecat.adapters.llm.schemas.function_schema import FunctionSchema

    return FunctionSchema(
        name=GET_CURRENT_TIME,
        description="Cho biết hôm nay là thứ mấy, ngày mấy và bây giờ là mấy giờ (giờ Việt Nam).",
        properties={},
        required=[],
    )


def make_schedule_handler(schedule: AcademicSchedule, transcript: TranscriptLogger | None = None):
    async def handler(params) -> None:
        topic = str(params.arguments.get("topic") or "")
        date = str(params.arguments.get("date") or "")
        result = get_academic_schedule(schedule, topic, date)
        offices = [o["office"] for o in result.get("offices", [])]
        other_days = [e["title"] for e in result.get("other_days", [])]
        logger.info(
            "tool={} topic={!r} date={!r} found={} events={} other_days={} offices={}",
            GET_ACADEMIC_SCHEDULE,
            topic,
            date,
            result["found"],
            [e["title"] for e in result["events"]],
            other_days,
            offices,
        )
        _log_tool_call(
            transcript,
            GET_ACADEMIC_SCHEDULE,
            {"topic": topic, "date": date},
            result["found"],
            events=[e["title"] for e in result["events"]],
            other_days=other_days or None,
            offices=offices or None,
        )
        await params.result_callback(result)

    return handler


def make_current_time_handler(
    schedule: AcademicSchedule, transcript: TranscriptLogger | None = None
):
    async def handler(params) -> None:
        result = get_current_time(schedule)
        logger.info("tool={} now={}", GET_CURRENT_TIME, result["now"]["text"])
        _log_tool_call(transcript, GET_CURRENT_TIME, {}, True, now=result["now"]["text"])
        await params.result_callback(result)

    return handler


def _log_tool_call(
    transcript: TranscriptLogger | None,
    name: str,
    arguments: dict[str, Any],
    found: bool,
    **extra: Any,
) -> None:
    """Ghi lượt gọi tool vào transcript: bằng chứng câu trả lời dựa trên tài liệu nào."""
    if transcript is not None:
        details = {k: v for k, v in extra.items() if v is not None}
        transcript.write("tool", name, arguments=arguments, found=found, **details)
