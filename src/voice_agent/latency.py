"""Bài nâng cao C — đo latency tự động cho từng lượt hỏi đáp.

Latency một lượt = từ lúc người dùng thật sự ngừng nói đến lúc bot phát âm thanh đầu tiên::

    latency_s = t(BotStartedSpeakingFrame) - [t(VADUserStoppedSpeakingFrame) - stop_secs]

VAD chỉ báo dừng sau ``stop_secs`` giây im lặng, nên trừ ``stop_secs`` để lấy đúng lúc ngừng
nói (cùng quy ước với ``UserBotLatencyObserver`` của Pipecat). Nhờ vậy tăng ``VAD_STOP_SECS``
hiện ra trong số đo thay vì bị giấu đi. Mọi mốc lấy từ đồng hồ của pipeline lúc frame được
đẩy đi, nên không bị lệch vì hàng đợi của observer.

Mỗi lượt ghi thêm một dòng vào transcript JSONL::

    {"role": "metrics", "text": "latency", "turn": 1, "latency_s": 1.92,
     "vad_to_bot_s": 1.72, "turn_to_bot_s": 1.1, "stop_secs": 0.2, "anchor": "vad"}

- ``vad_to_bot_s``: từ lúc VAD báo dừng (đã chờ xong ``stop_secs``).
- ``turn_to_bot_s``: từ lúc chốt hết lượt người dùng (≈ STT + LLM + tool + TTS).
- ``anchor``: ``vad`` khi có VAD cục bộ; ``turn`` khi không có (vd: model realtime tự làm VAD).

Xem thống kê: ``voice-agent latency logs/transcript-*.jsonl`` (mean, p50, p90).
"""

from __future__ import annotations

import glob
import json
import math
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    UserTurnIdleFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.processors.frame_processor import FrameDirection

from .transcript import TranscriptLogger

LATENCY_ROLE = "metrics"
LATENCY_TEXT = "latency"
NS_PER_SECOND = 1_000_000_000


@dataclass(frozen=True)
class TurnLatency:
    turn: int
    latency_s: float
    vad_to_bot_s: float | None
    turn_to_bot_s: float
    stop_secs: float | None
    anchor: str

    def as_record(self) -> dict[str, object]:
        rounded = {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}
        return {k: v for k, v in rounded.items() if v is not None}


class LatencyTracker:
    """Máy trạng thái thuần Python: nhận các mốc thời gian (giây), trả latency của mỗi lượt.

    Chỉ đo khi một lượt người dùng đã thật sự kết thúc rồi bot mới nói, nên câu chào, câu
    nhắc khi im lặng và các câu sau của cùng một câu trả lời không bị tính.
    """

    def __init__(self) -> None:
        self.turns = 0
        self._reset()

    def _reset(self) -> None:
        self._vad_stop: float | None = None
        self._stop_secs: float = 0.0
        self._turn_end: float | None = None

    def user_started(self) -> None:
        """Người dùng nói (tiếp): lượt cũ chưa được trả lời thì bỏ, đo lại từ lần dừng sau."""
        self._reset()

    def vad_stopped(self, at: float, stop_secs: float) -> None:
        self._vad_stop = at
        self._stop_secs = stop_secs

    def turn_stopped(self, at: float) -> None:
        self._turn_end = at

    def user_idle(self) -> None:
        """Người dùng im lặng quá lâu: lượt treo (không được trả lời) không còn ý nghĩa."""
        self._reset()

    def bot_started(self, at: float) -> TurnLatency | None:
        if self._turn_end is None:
            return None
        if self._vad_stop is not None:
            speech_end = self._vad_stop - self._stop_secs
            vad_to_bot, stop_secs, anchor = at - self._vad_stop, self._stop_secs, "vad"
        else:
            speech_end = self._turn_end
            vad_to_bot, stop_secs, anchor = None, None, "turn"
        self.turns += 1
        result = TurnLatency(
            turn=self.turns,
            latency_s=at - speech_end,
            vad_to_bot_s=vad_to_bot,
            turn_to_bot_s=at - self._turn_end,
            stop_secs=stop_secs,
            anchor=anchor,
        )
        self._reset()
        return result


class LatencyObserver(BaseObserver):
    """Observer Pipecat: đổi frame thành mốc thời gian cho ``LatencyTracker``, ghi transcript."""

    def __init__(self, transcript: TranscriptLogger | None = None, **kwargs):
        # Mỗi frame chỉ cần thấy một lần (lúc được đẩy đi lần đầu), không cần mọi chặng.
        super().__init__(observe_every_push=False, **kwargs)
        self._transcript = transcript
        self.tracker = LatencyTracker()
        self.measurements: list[TurnLatency] = []

    async def on_push_frame(self, data: FramePushed):
        # Frame VAD và BotStartedSpeaking được broadcast hai chiều; chỉ đọc chiều xuôi.
        if data.direction != FrameDirection.DOWNSTREAM:
            return
        frame = data.frame
        at = data.timestamp / NS_PER_SECOND
        if isinstance(frame, VADUserStartedSpeakingFrame):
            self.tracker.user_started()
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self.tracker.vad_stopped(at, frame.stop_secs)
        elif isinstance(frame, UserStoppedSpeakingFrame):
            self.tracker.turn_stopped(at)
        elif isinstance(frame, UserTurnIdleFrame):
            self.tracker.user_idle()
        elif isinstance(frame, BotStartedSpeakingFrame):
            measured = self.tracker.bot_started(at)
            if measured is not None:
                self._record(measured)

    def _record(self, measured: TurnLatency) -> None:
        self.measurements.append(measured)
        logger.info(
            "Latency lượt {}: {:.2f}s (VAD→bot {}, hết lượt→bot {:.2f}s)",
            measured.turn,
            measured.latency_s,
            "—" if measured.vad_to_bot_s is None else f"{measured.vad_to_bot_s:.2f}s",
            measured.turn_to_bot_s,
        )
        if self._transcript is not None:
            self._transcript.write(LATENCY_ROLE, LATENCY_TEXT, **measured.as_record())


# ----------------------------------------------------------------- thống kê (CLI)
@dataclass(frozen=True)
class LatencyStats:
    count: int
    mean: float
    p50: float
    p90: float
    min: float
    max: float


def percentile(values: Sequence[float], p: float) -> float:
    """Phân vị p (0..100), nội suy tuyến tính giữa hai hạng gần nhất (như numpy mặc định)."""
    if not values:
        raise ValueError("Không có số liệu để tính phân vị")
    if not 0 <= p <= 100:
        raise ValueError(f"p={p} phải nằm trong [0, 100]")
    ordered = sorted(values)
    rank = (len(ordered) - 1) * p / 100
    lo, hi = math.floor(rank), math.ceil(rank)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)


def compute_latency_stats(values: Sequence[float]) -> LatencyStats:
    if not values:
        raise ValueError("Không có số liệu latency")
    return LatencyStats(
        count=len(values),
        mean=sum(values) / len(values),
        p50=percentile(values, 50),
        p90=percentile(values, 90),
        min=min(values),
        max=max(values),
    )


def expand_paths(patterns: Iterable[str]) -> list[Path]:
    """Tự mở rộng ``*``: PowerShell không mở rộng wildcard cho chương trình bên ngoài."""
    paths: list[Path] = []
    for pattern in patterns:
        has_wildcard = any(ch in pattern for ch in "*?[")
        matches = sorted(glob.glob(pattern)) if has_wildcard else [pattern]
        paths.extend(Path(m) for m in matches)
    return list(dict.fromkeys(paths))


def read_latency_records(path: Path) -> list[dict]:
    """Các dòng latency trong một transcript; bỏ qua dòng hỏng thay vì dừng cả lệnh."""
    records = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("role") != LATENCY_ROLE:
            continue
        if row.get("text") != LATENCY_TEXT or not _valid_duration(row.get("latency_s")):
            continue
        if not _valid_duration(row.get("turn_to_bot_s")):
            row.pop("turn_to_bot_s", None)
        records.append(row)
    return records


def _valid_duration(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value < math.inf


def format_stats(label: str, stats: LatencyStats) -> str:
    return (
        f"{label}: n={stats.count}  mean={stats.mean:.2f}s  p50={stats.p50:.2f}s  "
        f"p90={stats.p90:.2f}s  min={stats.min:.2f}s  max={stats.max:.2f}s"
    )
