"""Lịch học vụ — dữ liệu có ngày tháng thay đổi theo học kỳ, cho tool thứ hai (bài nâng cao B).

File knowledge/schedule.json::

    {
      "name": "Lịch học vụ năm học 2026-2027",
      "utc_offset_hours": 7,
      "events": [
        {"title": "Đăng ký học phần học kỳ 2", "start": "2026-12-14", "end": "2026-12-25",
         "keywords": ["đăng ký tín chỉ", "mở cổng đăng ký"], "note": "Tối thiểu 12 tín chỉ."},
        {"title": "Nghỉ Tết Dương lịch", "start": "2027-01-01", "office_closed": true}
      ],
      "office_hours": [
        {"office": "Phòng Đào tạo", "place": "tầng 1 nhà A", "weekdays": [1, 2, 3, 4, 5],
         "sessions": [["08:00", "11:30"], ["13:30", "17:00"]], "keywords": ["phòng đào tạo"]}
      ]
    }

``weekdays``: 1 = thứ Hai ... 7 = Chủ nhật. Mốc có ``office_closed`` là ngày các phòng ban nghỉ.

Khác ``knowledge/faq.md`` (quy định ổn định), file này chứa mốc thời gian cụ thể. Logic thuần
Python, không import Pipecat, để test offline. Giờ của trường dùng độ lệch UTC cố định: Việt Nam
không đổi giờ theo mùa nên không cần thư viện ``tzdata`` (Windows không có sẵn cơ sở múi giờ).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .knowledge import STOPWORDS, normalize

WEEKDAYS_VI = ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật")
DEFAULT_UTC_OFFSET_HOURS = 7.0
MAX_EVENTS = 5

# Khớp chủ đề: tổng IDF của n-gram khớp / tổng IDF của n-gram trong chủ đề (giống knowledge
# base). Khớp ở tiêu đề/từ khoá tính đủ, khớp ở ghi chú tính một nửa. Giữ mốc đạt ngưỡng tuyệt
# đối và không kém mốc tốt nhất quá nhiều, để "học phí" không kéo theo mốc chỉ nhắc chữ "học".
NOTE_WEIGHT = 0.5
TOPIC_MIN_SCORE = 0.4
TOPIC_RELATIVE_SCORE = 0.75
# Bỏ dấu thì "thi" (thi cử) trùng "thì"; với lịch học vụ "thi" là từ khoá quan trọng.
TOPIC_STOPWORDS = STOPWORDS - {"thi"}
# Chủ đề chỉ gồm những từ này ("lịch học vụ sắp tới", "các mốc thời gian") là không nói rõ
# chủ đề nào: nếu không khớp mốc nào thì trả về các mốc sắp tới (đã bỏ dấu).
_GENERIC_TOPIC_TEXT = (
    "lich moc hoc vu ky sap toi thoi gian han chot khi ngay tuan thang nam nhung gi su kien "
    "quan trong tiep theo hien nay bay gio"
)
GENERIC_TOPIC_WORDS = frozenset(_GENERIC_TOPIC_TEXT.split(" "))
# Hỏi phòng ban "có làm việc không", "mấy giờ mở cửa": các từ này nói về giờ làm việc, không phải
# chủ đề để tìm mốc (nhiều ghi chú có cụm "ngày làm việc").
OFFICE_QUESTION_WORDS = frozenset({"lam", "viec", "mo", "dong", "cua", "gio", "tiep"})

_ISO_DATE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DAY_MONTH = re.compile(r"^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}))?$")
# Dạng nói (đã bỏ dấu): "ngày 22 tháng 1", "22 tháng 1 năm 2027".
_SPOKEN_DATE = re.compile(r"^(?:ngay )?(\d{1,2}) thang (\d{1,2})(?: nam (\d{4}))?$")
_RELATIVE_DAYS = {"hom nay": 0, "ngay mai": 1, "ngay kia": 2, "hom qua": -1}


class ScheduleError(ValueError):
    pass


def format_date_vi(day: date) -> str:
    """Ngày đọc được thành tiếng: "thứ Hai, ngày 14 tháng 12 năm 2026" (không đọc "14/12")."""
    return f"{WEEKDAYS_VI[day.weekday()]}, ngày {day.day} tháng {day.month} năm {day.year}"


def format_time_vi(clock: time) -> str:
    """Giờ đọc được thành tiếng: "8 giờ", "11 giờ 30"."""
    return f"{clock.hour} giờ" + (f" {clock.minute}" if clock.minute else "")


def describe_period(start: date, end: date) -> str:
    if start == end:
        return format_date_vi(start)
    return f"từ {format_date_vi(start)} đến {format_date_vi(end)}"


def describe_now(now: datetime) -> dict[str, str]:
    return {
        "date": now.date().isoformat(),
        "weekday": WEEKDAYS_VI[now.weekday()],
        "time": now.strftime("%H:%M"),
        "text": f"{format_date_vi(now.date())}, {now.hour} giờ {now.minute} phút",
    }


def parse_date(text: str, today: date) -> date:
    """Nhận YYYY-MM-DD, DD/MM/YYYY, DD/MM, "ngày 22 tháng 1", "hôm nay", "ngày mai"...

    Không nói năm thì lấy lần gần hôm nay nhất: giữa tháng 12 hỏi "22/1" là tháng 1 năm sau.
    LLM không tự biết hôm nay là ngày nào nên dễ đoán sai năm; để tool chọn năm thì an toàn hơn.
    """
    text = text.strip()
    spoken = normalize(text)
    if spoken in _RELATIVE_DAYS:
        return today + timedelta(days=_RELATIVE_DAYS[spoken])
    try:
        if match := _ISO_DATE.match(text):
            year, month, day = (int(g) for g in match.groups())
            return date(year, month, day)
        if match := _DAY_MONTH.match(text) or _SPOKEN_DATE.match(spoken):
            day, month = int(match[1]), int(match[2])
            if match[3]:
                return date(int(match[3]), month, day)
            return _nearest_date(day, month, today)
    except ValueError:
        pass
    raise ValueError(f"Ngày không hợp lệ: {text!r} (dùng dạng YYYY-MM-DD)")


def _nearest_date(day: int, month: int, today: date) -> date:
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:  # vd: 29/2 của năm không nhuận
            continue
    if not candidates:
        raise ValueError(f"Ngày {day}/{month} không tồn tại")
    return min(candidates, key=lambda d: abs((d - today).days))


def topic_words(text: str) -> list[str]:
    return [w for w in normalize(text).split() if w not in TOPIC_STOPWORDS]


def topic_grams(*phrases: str) -> set[str]:
    """Unigram + bigram của từng cụm riêng (không ghép bigram vắt qua hai từ khoá)."""
    grams: set[str] = set()
    for phrase in phrases:
        words = topic_words(phrase)
        grams.update(words)
        grams.update(f"{a} {b}" for a, b in zip(words, words[1:], strict=False))
    return grams


def is_generic_topic(topic: str) -> bool:
    return all(w in GENERIC_TOPIC_WORDS for w in topic_words(topic))


@dataclass(frozen=True)
class ScheduleEvent:
    title: str
    start: date
    end: date
    keywords: tuple[str, ...] = ()
    note: str = ""
    office_closed: bool = False  # ngày nghỉ lễ: các phòng ban không tiếp sinh viên

    def status(self, today: date) -> str:
        if today < self.start:
            return "sắp diễn ra"
        if today > self.end:
            return "đã kết thúc"
        return "đang diễn ra"

    def relative(self, today: date) -> str:
        """Khoảng cách tới hôm nay, tính sẵn để LLM không phải tự tính ngày."""
        if today < self.start:
            days = (self.start - today).days
            text = "bắt đầu ngày mai" if days == 1 else f"còn {days} ngày nữa mới bắt đầu"
            if self.end > self.start:
                # Đợt chưa mở vẫn hay bị hỏi "còn mấy ngày nữa là hết hạn" (gặp khi chạy thử).
                text += f", còn {(self.end - today).days} ngày nữa là kết thúc"
            return text
        if today > self.end:
            return f"đã kết thúc {(today - self.end).days} ngày trước"
        days_left = (self.end - today).days
        if days_left == 0:
            return "hôm nay là ngày cuối"
        return "ngày mai là ngày cuối" if days_left == 1 else f"còn {days_left} ngày nữa là hết hạn"

    def as_dict(self, today: date) -> dict[str, object]:
        data: dict[str, object] = {
            "title": self.title,
            "when": describe_period(self.start, self.end),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "status": self.status(today),
            "relative": self.relative(today),
        }
        if self.note:
            data["note"] = self.note
        return data


@dataclass(frozen=True)
class OfficeHours:
    """Giờ tiếp sinh viên cố định hằng tuần của một phòng ban (không phải mốc có ngày)."""

    office: str
    place: str
    weekdays: tuple[int, ...]  # như date.weekday(): 0 = thứ Hai ... 6 = Chủ nhật
    sessions: tuple[tuple[time, time], ...]
    keywords: tuple[str, ...]

    def hours_text(self) -> str:
        return " và ".join(
            f"từ {format_time_vi(start)} đến {format_time_vi(end)}" for start, end in self.sessions
        )

    def describe(self) -> str:
        days = list(self.weekdays)
        if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
            day_text = f"từ {WEEKDAYS_VI[days[0]]} đến {WEEKDAYS_VI[days[-1]]}"
        else:
            day_text = ", ".join(WEEKDAYS_VI[d] for d in days)
        return f"{day_text}, {self.hours_text()}"


class AcademicSchedule:
    def __init__(
        self,
        events: list[ScheduleEvent],
        *,
        utc_offset_hours: float = DEFAULT_UTC_OFFSET_HOURS,
        name: str = "",
        offices: list[OfficeHours] | tuple[OfficeHours, ...] = (),
    ):
        if not events:
            raise ScheduleError("Lịch học vụ rỗng: cần ít nhất một mốc trong 'events'")
        self.events = sorted(events, key=lambda e: (e.start, e.end, e.title))
        self.offices = list(offices)
        self.name = name
        self.tz = timezone(timedelta(hours=utc_offset_hours))
        self._grams = [
            (topic_grams(e.title, *e.keywords), topic_grams(e.note)) for e in self.events
        ]
        df: dict[str, int] = {}
        for main, note in self._grams:
            for gram in main | note:
                df[gram] = df.get(gram, 0) + 1
        n = len(self.events)
        self._idf = {g: math.log(1 + n / c) for g, c in df.items()}
        self._max_idf = math.log(1 + n)

    @classmethod
    def from_file(cls, path: Path) -> AcademicSchedule:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ScheduleError(f"{path}: JSON không hợp lệ ({exc})") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
            raise ScheduleError(f"{path}: cần một object có trường 'events' là list")
        events = [
            _parse_event(item, f"{path}: events[{i}]") for i, item in enumerate(raw["events"])
        ]
        try:
            offset = float(raw.get("utc_offset_hours", DEFAULT_UTC_OFFSET_HOURS))
        except (TypeError, ValueError) as exc:
            raise ScheduleError(f"{path}: 'utc_offset_hours' phải là số") from exc
        offices = raw.get("office_hours", [])
        if not isinstance(offices, list):
            raise ScheduleError(f"{path}: 'office_hours' phải là list")
        return cls(
            events,
            utc_offset_hours=offset,
            name=str(raw.get("name", "")),
            offices=[_parse_office(o, f"{path}: office_hours[{i}]") for i, o in enumerate(offices)],
        )

    def __len__(self) -> int:
        return len(self.events)

    def now(self) -> datetime:
        return datetime.now(self.tz)

    @property
    def first_day(self) -> date:
        return self.events[0].start

    @property
    def last_day(self) -> date:
        return max(e.end for e in self.events)

    def covers(self, day: date) -> bool:
        return self.first_day <= day <= self.last_day

    def topic_score(self, topic: str, index: int) -> float:
        query = topic_grams(topic)
        if not query:
            return 0.0
        weights = {g: self._idf.get(g, self._max_idf) for g in query}
        main, note = self._grams[index]
        matched = sum(
            w if g in main else NOTE_WEIGHT * w if g in note else 0.0 for g, w in weights.items()
        )
        return matched / sum(weights.values())

    def find(self, topic: str, limit: int = MAX_EVENTS) -> list[ScheduleEvent]:
        """Mốc khớp chủ đề, điểm cao trước; hoà điểm thì mốc sớm hơn trước."""
        scored = [(self.topic_score(topic, i), e) for i, e in enumerate(self.events)]
        scored = [(s, e) for s, e in scored if s >= TOPIC_MIN_SCORE]
        if not scored:
            return []
        best = max(s for s, _ in scored)
        kept = [(s, e) for s, e in scored if s >= TOPIC_RELATIVE_SCORE * best]
        kept.sort(key=lambda t: (-t[0], t[1].start))
        return [e for _, e in kept[:limit]]

    def on(self, day: date) -> list[ScheduleEvent]:
        return [e for e in self.events if e.start <= day <= e.end]

    def upcoming(self, today: date, limit: int = MAX_EVENTS) -> list[ScheduleEvent]:
        """Mốc đang diễn ra hoặc sắp tới, gần nhất trước."""
        return [e for e in self.events if e.end >= today][:limit]

    # ------------------------------------------------ giờ tiếp sinh viên của phòng ban
    def find_offices(self, topic: str) -> list[OfficeHours]:
        """Phòng ban được nhắc tới trong chủ đề (khớp nguyên cụm từ khoá, đã bỏ dấu).

        Không khớp theo từ lẻ như "giờ", "mở cửa": hỏi giờ mở cửa thư viện không được trả về
        giờ của phòng Đào tạo.
        """
        text = f" {normalize(topic)} "
        return [o for o in self.offices if any(f" {normalize(k)} " in text for k in o.keywords)]

    def without_office_words(self, topic: str) -> str:
        """Bỏ tên phòng ban khỏi chủ đề trước khi tìm mốc: nhiều ghi chú có nhắc "Phòng Đào tạo"
        nên giữ lại thì hỏi giờ làm việc của phòng sẽ kéo theo các mốc không liên quan."""
        text = f" {normalize(topic)} "
        keywords = {normalize(k) for o in self.offices for k in o.keywords}
        for keyword in sorted(keywords, key=len, reverse=True):
            text = text.replace(f" {keyword} ", " ")
        return " ".join(w for w in text.split() if w not in OFFICE_QUESTION_WORDS)

    def office_closure(self, office: OfficeHours, day: date) -> str | None:
        """Lý do phòng ban nghỉ ngày ``day`` (tên ngày lễ hoặc thứ không làm việc), None nếu làm."""
        holiday = next((e.title for e in self.on(day) if e.office_closed), None)
        if holiday is not None:
            return holiday
        if day.weekday() not in office.weekdays:
            return WEEKDAYS_VI[day.weekday()]
        return None

    def next_office_day(self, office: OfficeHours, after: date) -> date | None:
        for offset in range(1, 61):
            day = after + timedelta(days=offset)
            if self.office_closure(office, day) is None:
                return day
        return None

    def office_status(self, office: OfficeHours, now: datetime) -> str:
        """Lúc ``now`` phòng ban có đang tiếp sinh viên không; nếu nghỉ thì khi nào mở lại."""
        today, clock = now.date(), now.time().replace(tzinfo=None)
        sessions = office.sessions
        opening = sessions[0][0]
        closure = self.office_closure(office, today)
        if closure is not None:
            reason = f"hôm nay không làm việc ({closure})"
        elif clock < opening:
            return f"chưa đến giờ làm việc, hôm nay mở lúc {format_time_vi(opening)}"
        else:
            for i, (start, end) in enumerate(sessions):
                if start <= clock < end:
                    return f"đang làm việc, đến {format_time_vi(end)} thì nghỉ"
                resume = sessions[i + 1][0] if i + 1 < len(sessions) else None
                if resume is not None and end <= clock < resume:
                    pause = "nghỉ trưa" if end <= time(12) <= resume else "nghỉ giữa ca"
                    return f"đang {pause}, làm lại lúc {format_time_vi(resume)}"
            reason = "đã hết giờ làm việc hôm nay"
        reopen = self.next_office_day(office, today)
        if reopen is None:
            return reason
        return f"{reason}, mở lại lúc {format_time_vi(opening)} {format_date_vi(reopen)}"

    def office_on(self, office: OfficeHours, day: date) -> str:
        closure = self.office_closure(office, day)
        if closure is not None:
            return f"không làm việc ({closure})"
        text = f"có làm việc, {office.hours_text()}"
        if not self.covers(day):
            text += "; lịch không có thông tin nghỉ lễ của ngày này"
        return text

    def office_dict(
        self, office: OfficeHours, now: datetime, day: date | None = None
    ) -> dict[str, str]:
        data = {"office": office.office, "place": office.place, "hours": office.describe()}
        if day is None:
            data["status"] = self.office_status(office, now)
        else:
            data["day"] = format_date_vi(day)
            data["status"] = self.office_on(office, day)
        return {k: v for k, v in data.items() if v}


def _parse_event(item: object, where: str) -> ScheduleEvent:
    if not isinstance(item, dict):
        raise ScheduleError(f"{where}: phải là object")
    title = str(item.get("title", "")).strip()
    if not title:
        raise ScheduleError(f"{where}: cần 'title' không rỗng")
    try:
        start = date.fromisoformat(str(item.get("start", "")))
        end = date.fromisoformat(str(item.get("end") or item.get("start", "")))
    except ValueError as exc:
        raise ScheduleError(f"{where}: 'start'/'end' phải có dạng YYYY-MM-DD") from exc
    if end < start:
        raise ScheduleError(f"{where}: 'end' ({end}) trước 'start' ({start})")
    keywords = item.get("keywords", [])
    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        raise ScheduleError(f"{where}: 'keywords' phải là list chuỗi")
    office_closed = item.get("office_closed", False)
    if not isinstance(office_closed, bool):
        raise ScheduleError(f"{where}: 'office_closed' phải là true/false")
    return ScheduleEvent(
        title=title,
        start=start,
        end=end,
        keywords=tuple(k.strip() for k in keywords if k.strip()),
        note=str(item.get("note", "")).strip(),
        office_closed=office_closed,
    )


def _parse_office(item: object, where: str) -> OfficeHours:
    if not isinstance(item, dict):
        raise ScheduleError(f"{where}: phải là object")
    office = str(item.get("office", "")).strip()
    if not office:
        raise ScheduleError(f"{where}: cần 'office' không rỗng")
    weekdays = item.get("weekdays")
    if not isinstance(weekdays, list) or not weekdays:
        raise ScheduleError(f"{where}: cần 'weekdays' là list số từ 1 (thứ Hai) đến 7 (Chủ nhật)")
    if not all(isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 7 for d in weekdays):
        raise ScheduleError(f"{where}: 'weekdays' chỉ gồm số từ 1 (thứ Hai) đến 7 (Chủ nhật)")
    sessions: list[tuple[time, time]] = []
    for pair in item.get("sessions") or []:
        try:
            start, end = (time.fromisoformat(str(t)) for t in pair)
        except (TypeError, ValueError) as exc:
            raise ScheduleError(f"{where}: mỗi ca là một cặp giờ, vd ['08:00', '11:30']") from exc
        sessions.append((start, end))
    in_order = all(start < end for start, end in sessions) and all(
        a[1] <= b[0] for a, b in zip(sessions, sessions[1:], strict=False)
    )
    if not sessions or not in_order:
        raise ScheduleError(f"{where}: 'sessions' cần ít nhất một ca, giờ tăng dần, không chồng")
    keywords = item.get("keywords")
    if not isinstance(keywords, list) or not all(isinstance(k, str) for k in keywords):
        raise ScheduleError(f"{where}: 'keywords' phải là list chuỗi")
    keywords = [k.strip() for k in keywords if normalize(k)]
    if not keywords:
        raise ScheduleError(f"{where}: cần ít nhất một từ khoá để nhận ra phòng ban")
    return OfficeHours(
        office=office,
        place=str(item.get("place", "")).strip(),
        weekdays=tuple(sorted({d - 1 for d in weekdays})),
        sessions=tuple(sessions),
        keywords=tuple(keywords),
    )
