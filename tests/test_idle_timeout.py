"""Bài nâng cao D: người dùng im lặng thì hỏi lại, im lặng lần hai thì chào và kết thúc phiên."""

from __future__ import annotations

import pytest
from pipecat.frames.frames import EndFrame, TTSSpeakFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)

from voice_agent.bot import UserIdleHandler
from voice_agent.config import ConfigError, load_config
from voice_agent.prompts import IDLE_GOODBYE, IDLE_PROMPT
from voice_agent.transcript import TranscriptLogger, read_transcript


# ------------------------------------------------------------------ cấu hình
def test_idle_timeout_defaults_to_15_seconds(base_env):
    cfg = load_config(base_env)
    cfg.validate()
    assert cfg.user_idle_timeout_secs == 15.0
    assert cfg.summary()["idle timeout"] == "15.0s"


@pytest.mark.parametrize("value", ["0", "5", "30.5", "120"])
def test_zero_disables_and_range_is_inclusive(base_env, value):
    cfg = load_config({**base_env, "USER_IDLE_TIMEOUT_SECS": value})
    cfg.validate()
    assert cfg.user_idle_timeout_secs == float(value)
    if value == "0":
        assert cfg.summary()["idle timeout"] == "tắt"


@pytest.mark.parametrize("value", ["3", "4.9", "121", "-1"])
def test_out_of_range_timeout_rejected(base_env, value):
    with pytest.raises(ConfigError, match="USER_IDLE_TIMEOUT_SECS"):
        load_config({**base_env, "USER_IDLE_TIMEOUT_SECS": value}).validate()


def test_non_numeric_timeout_is_a_config_error(base_env):
    with pytest.raises(ConfigError, match="USER_IDLE_TIMEOUT_SECS"):
        load_config({**base_env, "USER_IDLE_TIMEOUT_SECS": "mười lăm"})


# ------------------------------------------------------------------ hành vi
class QueueSpy:
    """Thay ``worker.queue_frames``: ghi lại các lô frame bot định phát."""

    def __init__(self) -> None:
        self.batches: list[list] = []

    async def __call__(self, frames) -> None:
        self.batches.append(list(frames))


def make_handler(base_env, tmp_path, **env):
    cfg = load_config({**base_env, **env})
    transcript = TranscriptLogger("idle", log_dir=tmp_path)
    spy = QueueSpy()
    return UserIdleHandler(cfg, transcript, spy), spy, transcript


async def test_first_idle_asks_again_second_says_goodbye_then_ends(base_env, tmp_path):
    handler, spy, transcript = make_handler(base_env, tmp_path)

    await handler.on_idle()
    [[ask]] = spy.batches
    assert isinstance(ask, TTSSpeakFrame) and ask.text == IDLE_PROMPT["vi"]
    assert not handler.ended

    await handler.on_idle()
    goodbye, end = spy.batches[1]
    assert isinstance(goodbye, TTSSpeakFrame) and goodbye.text == IDLE_GOODBYE["vi"]
    assert isinstance(end, EndFrame)  # đi sau câu chào nên bot nói hết câu rồi mới dừng
    assert handler.ended

    events = [(r["count"], r["action"], r["timeout_s"]) for r in read_transcript(transcript.path)]
    assert events == [(1, "prompt", 15.0), (2, "end", 15.0)]


async def test_nothing_more_after_session_ended(base_env, tmp_path):
    handler, spy, _ = make_handler(base_env, tmp_path)
    for _ in range(3):
        await handler.on_idle()
    assert len(spy.batches) == 2


async def test_user_speaking_resets_the_counter(base_env, tmp_path):
    handler, spy, _ = make_handler(base_env, tmp_path)
    await handler.on_idle()
    handler.reset()  # on_user_turn_started: người dùng đã nói lại
    await handler.on_idle()
    assert [batch[0].text for batch in spy.batches] == [IDLE_PROMPT["vi"]] * 2
    assert not handler.ended


async def test_prompts_follow_agent_language(base_env, tmp_path):
    handler, spy, _ = make_handler(base_env, tmp_path, AGENT_LANGUAGE="en")
    await handler.on_idle()
    await handler.on_idle()
    assert [batch[0].text for batch in spy.batches] == [IDLE_PROMPT["en"], IDLE_GOODBYE["en"]]


def test_pipecat_user_aggregator_supports_idle_timeout():
    """Chặn lỗi khi nâng version Pipecat: tên tham số và tên sự kiện mà bot.py dùng phải còn."""
    user, _ = LLMContextAggregatorPair(
        LLMContext(), user_params=LLMUserAggregatorParams(user_idle_timeout=15.0)
    )
    # add_event_handler chỉ log cảnh báo (không báo lỗi) nếu tên sự kiện không tồn tại.
    assert "on_user_turn_idle" in user._event_handlers
    assert "on_user_turn_started" in user._event_handlers
