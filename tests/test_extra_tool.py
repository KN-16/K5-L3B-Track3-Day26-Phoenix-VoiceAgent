"""Bài nâng cao B: tool thứ hai ``get_academic_schedule`` (+ ``get_current_time``).

Dữ liệu thật trong knowledge/schedule.json; "hôm nay" được cố định để kết quả không đổi theo ngày
chạy test.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from voice_agent.config import PROJECT_ROOT, ConfigError, load_config
from voice_agent.prompts import build_system_prompt
from voice_agent.schedule import (
    AcademicSchedule,
    ScheduleError,
    format_date_vi,
    format_time_vi,
    parse_date,
)
from voice_agent.services import build_llm
from voice_agent.tools import (
    GET_ACADEMIC_SCHEDULE,
    GET_CURRENT_TIME,
    SEARCH_KNOWLEDGE,
    current_time_tool_schema,
    get_academic_schedule,
    get_current_time,
    make_current_time_handler,
    make_knowledge_handler,
    make_schedule_handler,
    schedule_tool_schema,
)
from voice_agent.transcript import TranscriptLogger, read_transcript

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 12, 16, 45, tzinfo=VN)  # thứ Bảy
TODAY = NOW.date()
SCHEDULE_FILE = PROJECT_ROOT / "knowledge" / "schedule.json"

EXAM = "Thi cuối kỳ học kỳ 1 năm học 2026-2027"
TUITION = "Hạn đóng học phí học kỳ 2"
APPEAL = "Nhận đơn phúc khảo điểm thi học kỳ 1"


@pytest.fixture(scope="module")
def schedule() -> AcademicSchedule:
    return AcademicSchedule.from_file(SCHEDULE_FILE)


def ask(schedule, topic="", date=""):
    return get_academic_schedule(schedule, topic, date, now=NOW)


def titles(result) -> list[str]:
    return [e["title"] for e in result["events"]]


class FakeParams:
    """Giả ``FunctionCallParams`` của Pipecat: chỉ cần arguments và result_callback."""

    def __init__(self, arguments: dict):
        self.arguments = arguments
        self.result = None

    async def result_callback(self, result, **kwargs):
        self.result = result


# ------------------------------------------------------------------ dữ liệu và ngày
def test_repo_schedule_file_is_valid(schedule):
    assert len(schedule) == 13
    assert (schedule.first_day, schedule.last_day) == (date(2026, 12, 7), date(2027, 3, 21))
    assert schedule.now().utcoffset() == timedelta(hours=7)
    assert all(e.keywords for e in schedule.events)


def test_dates_are_read_out_with_weekday():
    assert format_date_vi(date(2026, 12, 14)) == "thứ Hai, ngày 14 tháng 12 năm 2026"
    assert format_date_vi(date(2027, 1, 3)) == "Chủ nhật, ngày 3 tháng 1 năm 2027"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2027-01-22", date(2027, 1, 22)),
        ("22/01/2027", date(2027, 1, 22)),
        ("22/1", date(2027, 1, 22)),  # giữa tháng 12 hỏi tháng 1: năm sau, không phải năm nay
        ("20.12", date(2026, 12, 20)),
        ("ngày 22 tháng 1", date(2027, 1, 22)),
        ("Ngày mai", date(2026, 12, 13)),
        ("hôm qua", date(2026, 12, 11)),
    ],
)
def test_parse_date_formats(text, expected):
    assert parse_date(text, TODAY) == expected


@pytest.mark.parametrize("text", ["2027-02-30", "31/02", "tuần sau", "", "14/13/2026"])
def test_parse_date_rejects_invalid(text):
    with pytest.raises(ValueError):
        parse_date(text, TODAY)


def test_current_time_uses_school_timezone(schedule):
    result = get_current_time(schedule, NOW)
    assert result == {
        "found": True,
        "now": {
            "date": "2026-12-12",
            "weekday": "thứ Bảy",
            "time": "16:45",
            "text": "thứ Bảy, ngày 12 tháng 12 năm 2026, 16 giờ 45 phút",
        },
    }


# ------------------------------------------------------------------ tra theo chủ đề
def test_topic_returns_exact_dates_and_days_left(schedule):
    result = ask(schedule, "hạn đóng học phí")
    assert result["found"] is True and titles(result) == [TUITION]
    [event] = result["events"]
    assert event["when"] == (
        "từ thứ Bảy, ngày 6 tháng 3 năm 2027 đến thứ Bảy, ngày 20 tháng 3 năm 2027"
    )
    assert event["status"] == "sắp diễn ra"
    assert event["relative"] == "còn 84 ngày nữa mới bắt đầu, còn 98 ngày nữa là kết thúc"
    assert result["now"]["date"] == "2026-12-12"  # luôn kèm hôm nay để LLM nói "còn mấy ngày"


REGISTRATION = "Đăng ký học phần học kỳ 2 năm học 2026-2027"


@pytest.mark.parametrize(
    ("today", "title", "expected"),
    [
        # Mốc một ngày: chỉ có khoảng cách tới ngày đó.
        (TODAY, "Công bố điểm thi cuối kỳ học kỳ 1", "còn 41 ngày nữa mới bắt đầu"),
        (date(2026, 12, 13), REGISTRATION, "bắt đầu ngày mai, còn 12 ngày nữa là kết thúc"),
        (date(2026, 12, 25), REGISTRATION, "hôm nay là ngày cuối"),
        (date(2026, 12, 28), REGISTRATION, "đã kết thúc 3 ngày trước"),
    ],
)
def test_relative_days_are_precomputed(schedule, today, title, expected):
    [event] = [e for e in schedule.events if e.title == title]
    assert event.relative(today) == expected


@pytest.mark.parametrize(
    ("topic", "expected"),
    [
        ("học phí", [TUITION]),  # không kéo theo các mốc chỉ có chữ "học"
        ("rút học phần", ["Thời gian rút bớt học phần học kỳ 2"]),
        ("phúc khảo", [APPEAL]),
        ("lịch thi cuối kỳ", [EXAM]),
        # Bỏ dấu thì "thi" trùng "thì" (stopword của KB); với lịch thì "thi" phải được giữ.
        ("thi", [EXAM, "Công bố điểm thi cuối kỳ học kỳ 1", APPEAL]),
    ],
)
def test_topic_matching(schedule, topic, expected):
    assert titles(ask(schedule, topic)) == expected


@pytest.mark.parametrize("topic", ["bóng đá", "thời tiết"])
def test_unrelated_topic_is_not_found(schedule, topic):
    """Không có trong lịch thì found=false: LLM phải nói không biết, không bịa ngày."""
    result = ask(schedule, topic)
    assert (result["found"], result["reason"], result["events"]) == (False, "no_match", [])


@pytest.mark.parametrize("topic", ["", "lịch học vụ sắp tới", "các mốc quan trọng"])
def test_generic_question_lists_upcoming_events(schedule, topic):
    result = ask(schedule, topic)
    assert result["found"] is True and len(result["events"]) == 5
    ongoing, next_one = result["events"][:2]
    assert ongoing["status"] == "đang diễn ra"
    assert ongoing["relative"] == "còn 6 ngày nữa là hết hạn"
    assert next_one["title"] == "Đăng ký học phần học kỳ 2 năm học 2026-2027"
    assert next_one["relative"] == "còn 2 ngày nữa mới bắt đầu, còn 13 ngày nữa là kết thúc"


# ------------------------------------------------------------------ tra theo ngày
def test_date_lists_every_event_on_that_day(schedule):
    result = ask(schedule, date="22/1")
    assert result["found"] is True
    assert result["day"] == "thứ Sáu, ngày 22 tháng 1 năm 2027"
    assert titles(result) == [
        "Nộp hồ sơ xét tốt nghiệp đợt tháng 3 năm 2027",
        "Công bố điểm thi cuối kỳ học kỳ 1",
        APPEAL,
    ]


def test_date_and_topic_together(schedule):
    result = ask(schedule, "phúc khảo", "2027-01-22")
    assert titles(result) == [APPEAL] and "other_days" not in result


def test_topic_not_on_that_day_still_gets_its_dates(schedule):
    """CP4: hỏi "còn mấy ngày nữa là hết hạn đăng ký học phần", LLM gửi kèm date="hôm nay".
    Hôm nay không có mốc đó, tool vẫn trả ngày thật của mốc để bot không nói "không có"."""
    result = ask(schedule, "đăng ký học phần", "hôm nay")
    assert result["found"] is True and result["events"] == []
    registration = result["other_days"][0]
    assert registration["title"] == REGISTRATION
    assert registration["relative"] == "còn 2 ngày nữa mới bắt đầu, còn 13 ngày nữa là kết thúc"
    assert "other_days" in result["message"]


@pytest.mark.parametrize("topic", ["", "bóng đá"])
def test_day_without_events_is_still_an_answer(schedule, topic):
    result = ask(schedule, topic, "2026-12-28")
    assert result["found"] is True and result["events"] == []
    assert result["message"] == "Không có mốc học vụ nào." and "other_days" not in result


def test_date_outside_schedule(schedule):
    """LLM đoán sai năm (2025) thì tool nói rõ lịch có từ ngày nào đến ngày nào để hỏi lại."""
    result = ask(schedule, date="2025-01-22")
    assert (result["found"], result["reason"]) == (False, "out_of_range")
    assert "ngày 7 tháng 12 năm 2026" in result["message"]
    assert "ngày 21 tháng 3 năm 2027" in result["message"]


def test_invalid_date(schedule):
    result = ask(schedule, date="2027-02-30")
    assert (result["found"], result["reason"]) == (False, "invalid_date")


# ------------------------------------------------------------------ giờ tiếp sinh viên
OFFICE = "Phòng Đào tạo"
STUDENT_AFFAIRS = "Phòng Công tác Sinh viên"
WEEKLY_HOURS = "từ 8 giờ đến 11 giờ 30 và từ 13 giờ 30 đến 17 giờ"


def office_status(result) -> dict[str, str]:
    return {o["office"]: o["status"] for o in result.get("offices", [])}


def test_office_hours_match_the_faq(schedule):
    """Giờ làm việc có ở faq.md (search_knowledge) lẫn schedule.json (tính đang mở cửa không):
    hai nơi phải khớp nhau."""
    faq = (PROJECT_ROOT / "knowledge" / "faq.md").read_text(encoding="utf-8")
    assert [o.office for o in schedule.offices] == [OFFICE, STUDENT_AFFAIRS]
    for office in schedule.offices:
        assert office.describe() == f"từ thứ Hai đến thứ Sáu, {WEEKLY_HOURS}"
        assert office.place in faq
        for start, end in office.sessions:
            assert f"từ {format_time_vi(start)} đến {format_time_vi(end)}" in faq
    assert "từ thứ Hai đến thứ Sáu" in faq


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (
            NOW,
            "hôm nay không làm việc (thứ Bảy), mở lại lúc 8 giờ thứ Hai, ngày 14 tháng 12 năm 2026",
        ),
        (datetime(2026, 12, 14, 7, 0, tzinfo=VN), "chưa đến giờ làm việc, hôm nay mở lúc 8 giờ"),
        (datetime(2026, 12, 14, 9, 0, tzinfo=VN), "đang làm việc, đến 11 giờ 30 thì nghỉ"),
        (datetime(2026, 12, 14, 12, 0, tzinfo=VN), "đang nghỉ trưa, làm lại lúc 13 giờ 30"),
        (datetime(2026, 12, 14, 16, 59, tzinfo=VN), "đang làm việc, đến 17 giờ thì nghỉ"),
        (
            datetime(2026, 12, 31, 17, 0, tzinfo=VN),  # mai nghỉ Tết Dương lịch, rồi cuối tuần
            "đã hết giờ làm việc hôm nay, mở lại lúc 8 giờ thứ Hai, ngày 4 tháng 1 năm 2027",
        ),
        (
            datetime(2027, 2, 1, 9, 0, tzinfo=VN),
            "hôm nay không làm việc (Nghỉ Tết Nguyên đán 2027), "
            "mở lại lúc 8 giờ thứ Hai, ngày 22 tháng 2 năm 2027",
        ),
    ],
)
def test_office_status_is_computed_from_current_time(schedule, now, expected):
    result = get_academic_schedule(schedule, "phòng đào tạo có làm việc không", now=now)
    assert result["found"] is True and result["events"] == []
    assert office_status(result) == {OFFICE: expected}


@pytest.mark.parametrize(
    ("date_text", "expected"),
    [
        ("1/1", "không làm việc (Nghỉ Tết Dương lịch 2027)"),
        ("ngày mai", "không làm việc (Chủ nhật)"),
        ("14/12", f"có làm việc, {WEEKLY_HOURS}"),
        # Ngoài khoảng lịch thì chỉ biết giờ hằng tuần: nói rõ không có thông tin nghỉ lễ.
        ("30/4", f"có làm việc, {WEEKLY_HOURS}; lịch không có thông tin nghỉ lễ của ngày này"),
    ],
)
def test_office_status_on_a_given_day(schedule, date_text, expected):
    result = ask(schedule, "phòng đào tạo", date_text)
    assert result["found"] is True
    assert office_status(result) == {OFFICE: expected}


def test_office_question_does_not_pull_events_that_only_mention_the_office(schedule):
    """Ghi chú của nhiều mốc có chữ "Phòng Đào tạo"; hỏi giờ làm việc thì không kéo theo chúng."""
    result = ask(schedule, "phòng đào tạo")
    assert result["events"] == [] and list(office_status(result)) == [OFFICE]
    assert list(office_status(ask(schedule, "giờ tiếp sinh viên"))) == [OFFICE, STUDENT_AFFAIRS]
    mixed = ask(schedule, "hạn nộp hồ sơ tốt nghiệp ở phòng đào tạo")
    assert titles(mixed) == ["Nộp hồ sơ xét tốt nghiệp đợt tháng 3 năm 2027"]
    assert list(office_status(mixed)) == [OFFICE]


@pytest.mark.parametrize("topic", ["thư viện mở cửa mấy giờ", "giờ làm việc"])
def test_other_opening_hours_are_not_office_hours(schedule, topic):
    """Không khớp theo từ lẻ ("giờ", "mở cửa"): giờ thư viện không có trong lịch."""
    result = ask(schedule, topic)
    assert (result["found"], result["reason"]) == (False, "no_match")
    assert "offices" not in result


# ------------------------------------------------------------------ đọc file lịch
@pytest.mark.parametrize(
    ("content", "error"),
    [
        ("{hỏng", "JSON"),
        ('{"events": {}}', "events"),
        ('{"events": []}', "rỗng"),
        ('{"events": [{"title": "", "start": "2027-01-01"}]}', "title"),
        ('{"events": [{"title": "A", "start": "01/01/2027"}]}', "YYYY-MM-DD"),
        ('{"events": [{"title": "A", "start": "2027-01-02", "end": "2027-01-01"}]}', "trước"),
        ('{"events": [{"title": "A", "start": "2027-01-01", "keywords": "x"}]}', "keywords"),
        ('{"utc_offset_hours": "VN", "events": [{"title": "A", "start": "2027-01-01"}]}', "utc"),
        ('{"events": [{"title": "A", "start": "2027-01-01", "office_closed": 1}]}', "office"),
    ],
)
def test_bad_schedule_file_is_rejected(tmp_path, content, error):
    path = tmp_path / "schedule.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ScheduleError, match=error):
        AcademicSchedule.from_file(path)


def test_single_day_event_may_omit_end(tmp_path):
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps({"events": [{"title": "A", "start": "2027-01-01"}]}), "utf-8")
    [event] = AcademicSchedule.from_file(path).events
    assert event.start == event.end == date(2027, 1, 1)


VALID_OFFICE = {"office": "P", "weekdays": [1], "sessions": [["08:00", "11:00"]], "keywords": ["p"]}


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"office": ""}, "office"),
        ({"weekdays": []}, "weekdays"),
        ({"weekdays": [0]}, "weekdays"),
        ({"sessions": [["8h", "11h"]]}, "cặp giờ"),
        ({"sessions": [["08:00", "12:00"], ["11:00", "17:00"]]}, "chồng"),
        ({"keywords": []}, "từ khoá"),
    ],
)
def test_bad_office_hours_are_rejected(tmp_path, change, error):
    data = {"events": [{"title": "A", "start": "2027-01-01"}], "office_hours": [VALID_OFFICE]}
    data["office_hours"] = [{**VALID_OFFICE, **change}]
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ScheduleError, match=error):
        AcademicSchedule.from_file(path)


# ------------------------------------------------------------------ nối vào bot
def test_schedule_enabled_by_default_and_can_be_disabled(base_env):
    cfg = load_config(base_env)
    cfg.validate()
    assert cfg.schedule_path == SCHEDULE_FILE
    prompt = build_system_prompt(cfg)
    assert GET_ACADEMIC_SCHEDULE in prompt and GET_CURRENT_TIME in prompt
    assert "6. Nếu không nghe rõ" in prompt  # 6 quy tắc gốc vẫn giữ nguyên, lịch nối thêm sau

    off = load_config({**base_env, "SCHEDULE_PATH": ""})
    off.validate()
    assert off.schedule_path is None and off.summary()["schedule"] == "tắt"
    assert GET_ACADEMIC_SCHEDULE not in build_system_prompt(off)


def test_missing_schedule_file_is_a_config_error(base_env, tmp_path):
    env = {**base_env, "SCHEDULE_PATH": str(tmp_path / "khong-co.json")}
    with pytest.raises(ConfigError, match="SCHEDULE_PATH"):
        load_config(env).validate()


def test_tool_schemas():
    schedule_schema, time_schema = schedule_tool_schema(), current_time_tool_schema()
    assert schedule_schema.name == GET_ACADEMIC_SCHEDULE
    assert set(schedule_schema.properties) == {"topic", "date"}
    assert schedule_schema.required == []  # hỏi "sắp tới có gì" thì không cần tham số nào
    assert time_schema.name == GET_CURRENT_TIME and time_schema.properties == {}


def test_tools_register_on_llm(base_env, schedule):
    llm = build_llm(load_config(base_env), "x")
    llm.register_function(GET_ACADEMIC_SCHEDULE, make_schedule_handler(schedule))
    llm.register_function(GET_CURRENT_TIME, make_current_time_handler(schedule))
    assert llm.has_function(GET_ACADEMIC_SCHEDULE) and llm.has_function(GET_CURRENT_TIME)


async def test_handlers_answer_and_log_tool_calls(schedule, tmp_path):
    transcript = TranscriptLogger("tools", log_dir=tmp_path)

    params = FakeParams({"topic": "học phí", "date": None})
    await make_schedule_handler(schedule, transcript)(params)
    assert params.result["found"] is True and titles(params.result) == [TUITION]

    params = FakeParams({})
    await make_current_time_handler(schedule, transcript)(params)
    assert params.result["found"] is True and params.result["now"]["weekday"]

    params = FakeParams({"topic": "phòng đào tạo"})
    await make_schedule_handler(schedule, transcript)(params)
    assert list(office_status(params.result)) == [OFFICE]

    params = FakeParams({"topic": "đăng ký học phần", "date": "2027-01-22"})
    await make_schedule_handler(schedule, transcript)(params)

    schedule_row, time_row, office_row, other_day_row = read_transcript(transcript.path)
    assert schedule_row["role"] == "tool" and schedule_row["text"] == GET_ACADEMIC_SCHEDULE
    assert schedule_row["arguments"] == {"topic": "học phí", "date": ""}
    assert schedule_row["events"] == [TUITION] and "offices" not in schedule_row
    assert time_row["text"] == GET_CURRENT_TIME and time_row["found"] is True
    assert office_row["offices"] == [OFFICE] and office_row["found"] is True
    assert "other_days" not in schedule_row and other_day_row["events"] == []
    assert other_day_row["other_days"][0] == REGISTRATION


async def test_knowledge_tool_call_is_logged_as_evidence(base_env, tmp_path):
    from voice_agent.knowledge import KnowledgeBase

    cfg = load_config(base_env)
    kb = KnowledgeBase.from_file(cfg.knowledge_path)
    transcript = TranscriptLogger("kb", log_dir=tmp_path)
    params = FakeParams({"query": "câu hỏi"})
    await make_knowledge_handler(kb, cfg, transcript)(params)

    [row] = read_transcript(transcript.path)
    assert row["role"] == "tool" and row["text"] == SEARCH_KNOWLEDGE
    assert row["arguments"] == {"query": "câu hỏi"} and row["found"] is True
    assert row["top_question"] == "Câu hỏi?"
