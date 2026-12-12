"""Bài nâng cao E: PIPELINE_MODE=realtime dùng OpenAI Realtime (speech-to-speech).

Constructor của Pipecat không mở WebSocket nên dựng service được với key giả, giống
``tests/test_pipeline.py``. Không test nào gọi mạng.
"""

from __future__ import annotations

import dataclasses

import pytest
from pipecat.frames.frames import EndFrame, LLMMessagesAppendFrame, TTSSpeakFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)

from voice_agent.bot import UserIdleHandler
from voice_agent.config import DEFAULT_REALTIME_MODEL, ConfigError, load_config, redact_secrets
from voice_agent.knowledge import KnowledgeBase
from voice_agent.prompts import IDLE_GOODBYE, IDLE_PROMPT, SAY_VERBATIM, build_system_prompt
from voice_agent.schedule import AcademicSchedule
from voice_agent.services import (
    REALTIME_TRANSCRIPTION_FALLBACK,
    build_realtime_llm,
    build_voice_services,
    realtime_transcription_model,
)
from voice_agent.tools import (
    GET_ACADEMIC_SCHEDULE,
    GET_CURRENT_TIME,
    SEARCH_KNOWLEDGE,
    make_current_time_handler,
    make_knowledge_handler,
    make_schedule_handler,
)
from voice_agent.transcript import TranscriptLogger, read_transcript

from .conftest import ROOT

REALTIME = {"PIPELINE_MODE": "realtime"}


def realtime_cfg(base_env, **env):
    cfg = load_config({**base_env, **REALTIME, **env})
    cfg.validate()
    return cfg


def session_of(llm):
    return llm._settings.session_properties


# ------------------------------------------------------------------ cấu hình
def test_cascade_is_the_default(base_env):
    cfg = load_config(base_env)
    cfg.validate()
    assert cfg.pipeline_mode == "cascade"
    assert cfg.realtime_model == DEFAULT_REALTIME_MODEL == "gpt-realtime-2.1-mini"
    assert cfg.summary()["pipeline"] == "cascade"


def test_realtime_mode_and_model_from_env(base_env):
    cfg = realtime_cfg(base_env, PIPELINE_MODE="Realtime", REALTIME_MODEL="gpt-realtime-2.1")
    assert cfg.pipeline_mode == "realtime"
    assert cfg.realtime_model == "gpt-realtime-2.1"
    assert cfg.summary()["pipeline"] == "realtime (openai:gpt-realtime-2.1)"


def test_empty_realtime_model_falls_back_to_default(base_env):
    assert realtime_cfg(base_env, REALTIME_MODEL="").realtime_model == DEFAULT_REALTIME_MODEL


def test_unknown_pipeline_mode_rejected(base_env):
    with pytest.raises(ConfigError, match="PIPELINE_MODE"):
        load_config({**base_env, "PIPELINE_MODE": "speech2speech"}).validate()


def test_blank_realtime_model_rejected(base_env):
    cfg = dataclasses.replace(load_config({**base_env, **REALTIME}), realtime_model=" ")
    with pytest.raises(ConfigError, match="REALTIME_MODEL"):
        cfg.validate()


def test_realtime_needs_only_openai_key(base_env):
    # Realtime không dùng LLM/STT/TTS provider của cascade nên không đòi key của chúng.
    cfg = realtime_cfg(base_env, LLM_PROVIDER="anthropic", STT_PROVIDER="deepgram")
    assert cfg.required_providers() == {"openai"}
    with pytest.raises(ConfigError, match="OPENAI_API_KEY"):
        load_config({**base_env, **REALTIME, "OPENAI_API_KEY": "sk-replace_me"}).validate()


def test_env_example_documents_bonus_e_with_safe_defaults():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "PIPELINE_MODE=cascade" in lines  # CI và người mới chạy luôn ở cascade
    assert f"REALTIME_MODEL={DEFAULT_REALTIME_MODEL}" in lines


# ------------------------------------------------------------------ factory
def test_voice_services_follow_pipeline_mode(base_env):
    cascade = load_config(base_env)
    stt, llm, tts = build_voice_services(cascade, build_system_prompt(cascade))
    assert [type(s).__name__ for s in (stt, llm, tts)] == [
        "OpenAISTTService",
        "OpenAILLMService",
        "OpenAIRealtimeTTSService",
    ]

    realtime = realtime_cfg(base_env)
    stt, llm, tts = build_voice_services(realtime, build_system_prompt(realtime))
    assert stt is None and tts is None  # bot.py bỏ hai khâu này khỏi pipeline
    assert type(llm).__name__ == "OpenAIRealtimeLLMService"


def test_unknown_mode_has_no_services(base_env):
    cfg = dataclasses.replace(load_config(base_env), pipeline_mode="other")
    with pytest.raises(ValueError, match="PIPELINE_MODE"):
        build_voice_services(cfg, "x")


def test_realtime_session_reuses_cascade_prompt_voice_and_language(base_env):
    cfg = realtime_cfg(base_env, TTS_VOICE="cedar", TTS_SPEED="1.1", STT_MODEL="gpt-4o-transcribe")
    prompt = build_system_prompt(cfg)
    llm = build_realtime_llm(cfg, prompt)
    session = session_of(llm)

    assert llm._settings.model == session.model == DEFAULT_REALTIME_MODEL
    assert f"model={DEFAULT_REALTIME_MODEL}" in llm.base_url
    assert session.instructions == prompt and SEARCH_KNOWLEDGE in prompt
    assert session.output_modalities == ["audio"]
    assert (session.audio.output.voice, session.audio.output.speed) == ("cedar", 1.1)
    transcription = session.audio.input.transcription
    assert (transcription.model, transcription.language) == ("gpt-4o-transcribe", "vi")
    # Không chuyển LLM_MAX_TOKENS sang: token đầu ra gồm cả âm thanh, 150 sẽ cắt cụt câu nói.
    assert session.max_output_tokens is None


def test_turns_are_driven_by_local_vad(base_env):
    """turn_detection=False: Silero VAD + smart-turn cục bộ chốt lượt, giống hệt cascade.

    Nếu bật VAD phía server cùng lúc với VAD cục bộ, cả hai cùng phát frame bắt đầu/kết thúc lượt.
    """
    llm = build_realtime_llm(realtime_cfg(base_env), "x")
    session = session_of(llm)
    assert session.audio.input.turn_detection is False
    # Phải còn trong session.update gửi lên OpenAI (exclude_none không được bỏ giá trị False).
    payload = session.model_dump(exclude_none=True)
    assert payload["audio"]["input"]["turn_detection"] is False
    metadata = llm.service_metadata_frame()
    assert metadata.is_realtime_service
    assert metadata.user_turn_strategies is None  # không khuyên dùng lượt do server quyết định


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, "gpt-4o-transcribe"),  # mặc định STT của OpenAI trong config.py
        ({"STT_MODEL": "gpt-4o-mini-transcribe"}, "gpt-4o-mini-transcribe"),
        ({"STT_PROVIDER": "deepgram", "STT_MODEL": "nova-3"}, REALTIME_TRANSCRIPTION_FALLBACK),
    ],
)
def test_transcription_model_for_the_transcript(base_env, env, expected):
    assert realtime_transcription_model(realtime_cfg(base_env, **env)) == expected


def test_all_tools_register_on_realtime_llm(base_env):
    cfg = realtime_cfg(base_env)
    llm = build_realtime_llm(cfg, build_system_prompt(cfg))
    kb = KnowledgeBase.from_file(cfg.knowledge_path)
    schedule = AcademicSchedule.from_file(ROOT / "knowledge" / "schedule.json")
    llm.register_function(SEARCH_KNOWLEDGE, make_knowledge_handler(kb, cfg))
    llm.register_function(GET_ACADEMIC_SCHEDULE, make_schedule_handler(schedule))
    llm.register_function(GET_CURRENT_TIME, make_current_time_handler(schedule))
    for name in (SEARCH_KNOWLEDGE, GET_ACADEMIC_SCHEDULE, GET_CURRENT_TIME):
        assert llm.has_function(name)


def test_realtime_prompt_keeps_grounding_rules(base_env):
    prompt = build_system_prompt(realtime_cfg(base_env))
    assert "Không bịa thông tin" in prompt
    assert "get_academic_schedule" in prompt  # SCHEDULE_PATH mặc định bật tool lịch


def test_no_filler_rule_only_in_realtime(base_env):
    """Câu đệm "để mình tra tài liệu" làm câu trả lời thật đến muộn ~4 s (đo phiên dd59aa46)."""
    cascade = build_system_prompt(load_config(base_env))
    with_schedule = build_system_prompt(realtime_cfg(base_env))
    without_schedule = build_system_prompt(realtime_cfg(base_env, SCHEDULE_PATH=""))
    assert with_schedule.startswith(cascade)  # cascade giữ nguyên prompt đã đo ở CP4
    assert "call tools silently" in with_schedule and "call tools silently" not in cascade
    assert "\n10. Cần tra tool thì gọi tool ngay" in with_schedule
    assert "\n7. Cần tra tool thì gọi tool ngay" in without_schedule


# ------------------------------------------------------------------ im lặng (bài D) ở realtime
class QueueSpy:
    def __init__(self) -> None:
        self.batches: list[list] = []

    async def __call__(self, frames) -> None:
        self.batches.append(list(frames))


def make_idle(base_env, tmp_path, **env):
    cfg = load_config({**base_env, **env})
    transcript = TranscriptLogger("idle-rt", log_dir=tmp_path)
    spy = QueueSpy()
    return UserIdleHandler(cfg, transcript, spy), spy, transcript


def spoken_instruction(frame) -> str:
    assert isinstance(frame, LLMMessagesAppendFrame) and frame.run_llm
    [message] = frame.messages
    assert message["role"] == "developer"
    return message["content"]


async def test_realtime_idle_asks_model_to_speak_then_ends_after_goodbye(base_env, tmp_path):
    handler, spy, transcript = make_idle(base_env, tmp_path, **REALTIME)

    await handler.on_idle()
    [[ask]] = spy.batches
    assert spoken_instruction(ask) == SAY_VERBATIM.format(text=IDLE_PROMPT["vi"])
    await handler.on_assistant_turn_stopped()  # câu nhắc nói xong: chưa kết thúc
    assert len(spy.batches) == 1 and not handler.ended

    await handler.on_idle()
    [goodbye] = spy.batches[1]  # chưa gửi EndFrame: model chưa nói câu chào
    assert spoken_instruction(goodbye) == SAY_VERBATIM.format(text=IDLE_GOODBYE["vi"])
    assert handler.ended

    await handler.on_assistant_turn_stopped()
    [[end]] = spy.batches[2:]
    assert isinstance(end, EndFrame)
    await handler.on_assistant_turn_stopped()
    await handler.on_idle()
    assert len(spy.batches) == 3  # không gửi thêm gì sau khi đã kết thúc

    events = [(r["count"], r["action"]) for r in read_transcript(transcript.path)]
    assert events == [(1, "prompt"), (2, "end")]


async def test_cascade_idle_behaviour_is_unchanged(base_env, tmp_path):
    handler, spy, _ = make_idle(base_env, tmp_path)
    await handler.on_idle()
    await handler.on_idle()
    await handler.on_assistant_turn_stopped()  # cascade: EndFrame đã đi cùng câu chào
    assert [type(f) for batch in spy.batches for f in batch] == [
        TTSSpeakFrame,
        TTSSpeakFrame,
        EndFrame,
    ]


def test_pipecat_user_aggregator_has_realtime_transcript_event():
    """bot.py ghi câu người dùng ở realtime qua sự kiện này; chặn lỗi khi nâng version Pipecat."""
    user, assistant = LLMContextAggregatorPair(
        LLMContext(), user_params=LLMUserAggregatorParams(user_idle_timeout=15.0)
    )
    assert "on_user_turn_message_added" in user._event_handlers
    assert "on_assistant_turn_stopped" in assistant._event_handlers


# ------------------------------------------------------------------ failure policy
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "Error code: 401 - Incorrect API key provided: sk-inval*********-key.",
            "Error code: 401 - Incorrect API key provided: sk-***.",
        ),
        ("You have no credits remaining.", "You have no credits remaining."),
        ("key sk-proj-AbCdEf0123456789 và dg-abc123", "key sk-*** và dg-***"),
    ],
)
def test_provider_errors_are_logged_without_keys(message, expected):
    assert redact_secrets(message) == expected


def test_pipecat_worker_reports_pipeline_errors():
    """bot.py ghi lỗi provider (401/429/timeout) vào transcript qua sự kiện này."""
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineWorker

    assert "on_pipeline_error" in PipelineWorker(Pipeline([]))._event_handlers
