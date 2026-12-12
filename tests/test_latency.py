"""Bài nâng cao C: observer đo latency từng lượt, thống kê và lệnh ``voice-agent latency``."""

from __future__ import annotations

import json

import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    UserTurnIdleFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection

from voice_agent.cli import main
from voice_agent.latency import (
    LatencyObserver,
    compute_latency_stats,
    expand_paths,
    percentile,
    read_latency_records,
)
from voice_agent.transcript import TranscriptLogger, read_transcript

NS = 1_000_000_000


def pushed(frame, at_s: float, direction=FrameDirection.DOWNSTREAM) -> FramePushed:
    """Một lần đẩy frame lúc ``at_s`` giây theo đồng hồ pipeline."""
    return FramePushed(
        source=None, destination=None, frame=frame, direction=direction, timestamp=int(at_s * NS)
    )


async def feed(observer: LatencyObserver, events, direction=FrameDirection.DOWNSTREAM):
    for frame, at in events:
        await observer.on_push_frame(pushed(frame, at, direction))


def one_turn(stop_at: float, stop_secs: float, turn_end: float, bot_at: float):
    return [
        (VADUserStartedSpeakingFrame(), stop_at - 2.0),
        (VADUserStoppedSpeakingFrame(stop_secs=stop_secs), stop_at),
        (UserStoppedSpeakingFrame(), turn_end),
        (BotStartedSpeakingFrame(), bot_at),
    ]


# ------------------------------------------------------------------ thống kê
def test_percentile_interpolates_between_ranks():
    assert percentile([1, 2, 3, 4], 50) == pytest.approx(2.5)
    assert percentile(list(range(1, 11)), 90) == pytest.approx(9.1)
    assert percentile([2.0], 90) == 2.0


def test_compute_latency_stats():
    stats = compute_latency_stats([1.0, 2.0, 3.0, 4.0, 10.0])
    assert stats.count == 5
    assert stats.mean == pytest.approx(4.0)
    assert stats.p50 == pytest.approx(3.0)
    assert stats.p90 == pytest.approx(7.6)  # hạng 3.6 → 4 + (10 - 4) * 0.6
    assert (stats.min, stats.max) == (1.0, 10.0)


def test_stats_reject_empty_input():
    with pytest.raises(ValueError):
        compute_latency_stats([])
    with pytest.raises(ValueError):
        percentile([1.0], 101)


# ------------------------------------------------------------------ observer
@pytest.mark.parametrize("stop_secs", [0.2, 0.8])
async def test_latency_counts_from_real_end_of_speech(tmp_path, stop_secs):
    """latency = bot nói - (VAD dừng - stop_secs): VAD_STOP_SECS lớn hơn thì latency lớn hơn."""
    transcript = TranscriptLogger("lat", log_dir=tmp_path)
    observer = LatencyObserver(transcript)
    await feed(observer, one_turn(stop_at=10.0, stop_secs=stop_secs, turn_end=10.5, bot_at=11.4))

    [row] = read_transcript(transcript.path)
    assert row["role"] == "metrics" and row["text"] == "latency"
    assert row["latency_s"] == pytest.approx(1.4 + stop_secs)
    assert row["vad_to_bot_s"] == pytest.approx(1.4)
    assert row["turn_to_bot_s"] == pytest.approx(0.9)
    assert row["stop_secs"] == stop_secs and row["anchor"] == "vad" and row["turn"] == 1


async def test_greeting_and_later_sentences_are_not_measured(tmp_path):
    observer = LatencyObserver(TranscriptLogger("lat", log_dir=tmp_path))
    await feed(observer, [(BotStartedSpeakingFrame(), 1.0)])  # câu chào: chưa ai hỏi
    await feed(observer, one_turn(stop_at=10.0, stop_secs=0.2, turn_end=10.4, bot_at=11.0))
    await feed(observer, [(BotStartedSpeakingFrame(), 13.0)])  # câu thứ hai của cùng câu trả lời
    assert [m.turn for m in observer.measurements] == [1]


async def test_upstream_copies_are_ignored(tmp_path):
    observer = LatencyObserver(TranscriptLogger("lat", log_dir=tmp_path))
    events = one_turn(stop_at=10.0, stop_secs=0.2, turn_end=10.4, bot_at=11.0)
    await feed(observer, events, direction=FrameDirection.UPSTREAM)
    assert observer.measurements == []


async def test_user_pausing_mid_sentence_measures_from_last_stop(tmp_path):
    observer = LatencyObserver(TranscriptLogger("lat", log_dir=tmp_path))
    await feed(
        observer,
        [
            (VADUserStoppedSpeakingFrame(stop_secs=0.2), 10.0),  # "ờ... cho em hỏi"
            (VADUserStartedSpeakingFrame(), 10.6),  # nói tiếp
            (VADUserStoppedSpeakingFrame(stop_secs=0.2), 12.0),
            (UserStoppedSpeakingFrame(), 12.3),
            (BotStartedSpeakingFrame(), 13.0),
        ],
    )
    assert observer.measurements[0].latency_s == pytest.approx(1.2)


async def test_idle_prompt_is_not_counted_as_a_reply(tmp_path):
    """Lượt không được trả lời (vd: chỉ có tiếng ồn) rồi bot nhắc vì im lặng: không phải latency."""
    observer = LatencyObserver(TranscriptLogger("lat", log_dir=tmp_path))
    await feed(
        observer,
        [
            (VADUserStoppedSpeakingFrame(stop_secs=0.2), 10.0),
            (UserStoppedSpeakingFrame(), 10.4),
            (UserTurnIdleFrame(quiet_secs=15.0), 25.4),
            (BotStartedSpeakingFrame(), 25.9),
        ],
    )
    assert observer.measurements == []


async def test_without_local_vad_measures_from_turn_end(tmp_path):
    """Model realtime tự làm VAD (bài E): chỉ có UserStoppedSpeakingFrame."""
    observer = LatencyObserver(TranscriptLogger("lat", log_dir=tmp_path))
    await feed(observer, [(UserStoppedSpeakingFrame(), 5.0), (BotStartedSpeakingFrame(), 5.8)])
    [measured] = observer.measurements
    assert measured.latency_s == pytest.approx(0.8)
    assert measured.anchor == "turn" and measured.vad_to_bot_s is None
    assert "vad_to_bot_s" not in measured.as_record()


# ------------------------------------------------------------------ CLI
def write_transcript(path, latencies, extra_rows=()):
    rows = [{"role": "user", "text": "câu hỏi"}, *extra_rows]
    rows += [
        {"role": "metrics", "text": "latency", "turn": i, "latency_s": v, "turn_to_bot_s": v - 0.5}
        for i, v in enumerate(latencies, start=1)
    ]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def test_read_latency_records_skips_other_rows_and_bad_lines(tmp_path):
    path = tmp_path / "transcript-a.jsonl"
    write_transcript(path, [1.5, 2.5], extra_rows=[{"role": "metrics", "text": "other"}])
    path.write_text(path.read_text(encoding="utf-8") + "\n{hỏng", encoding="utf-8")
    assert [r["latency_s"] for r in read_latency_records(path)] == [1.5, 2.5]


def test_cli_ignores_invalid_durations_and_keeps_valid_measurements(tmp_path, capsys):
    path = tmp_path / "transcript-a.jsonl"
    records = [
        {"role": "metrics", "text": "latency", "latency_s": value, "turn_to_bot_s": None}
        for value in (True, -1, float("nan"), float("inf"), "3", 1.75)
    ]
    write_transcript(path, [], extra_rows=records)
    assert main(["latency", str(path), "-v"]) == 0
    out = capsys.readouterr().out
    assert "n=1  mean=1.75s" in out
    assert "hết lượt" not in out


def test_cli_prints_mean_and_p90_for_glob_pattern(tmp_path, capsys):
    """PowerShell không tự mở rộng ``*`` nên CLI phải tự làm."""
    write_transcript(tmp_path / "transcript-a.jsonl", [1.0, 2.0, 3.0])
    write_transcript(tmp_path / "transcript-b.jsonl", [4.0])
    assert main(["latency", str(tmp_path / "transcript-*.jsonl"), "--verbose"]) == 0
    out = capsys.readouterr().out
    assert "transcript-a.jsonl: n=3  mean=2.00s  p50=2.00s  p90=2.80s" in out
    assert "TỔNG: n=4  mean=2.50s" in out
    assert "lượt 3: 3.00s" in out


def test_cli_fails_when_no_latency_recorded(tmp_path, capsys):
    path = tmp_path / "transcript-old.jsonl"
    write_transcript(path, [])
    assert main(["latency", str(path), str(tmp_path / "missing.jsonl")]) == 1
    out = capsys.readouterr().out
    assert "không có dòng latency" in out and "Không tìm thấy file" in out


def test_expand_paths_keeps_order_and_drops_duplicates(tmp_path):
    for name in ("transcript-b.jsonl", "transcript-a.jsonl"):
        (tmp_path / name).write_text("", encoding="utf-8")
    pattern = str(tmp_path / "transcript-*.jsonl")
    paths = expand_paths([pattern, str(tmp_path / "transcript-a.jsonl")])
    assert [p.name for p in paths] == ["transcript-a.jsonl", "transcript-b.jsonl"]
