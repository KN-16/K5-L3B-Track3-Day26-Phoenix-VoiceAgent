"""Provider openrouter: cùng model OpenAI gọi qua OpenRouter. Không test nào gọi mạng."""

from __future__ import annotations

import base64
from types import SimpleNamespace

import httpx
import pytest
from openai import APIConnectionError
from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame

from voice_agent import cli
from voice_agent.config import (
    OPENROUTER_BASE_URL,
    ConfigError,
    load_config,
    openrouter_model,
)
from voice_agent.openrouter import OpenRouterTTSService
from voice_agent.services import build_llm, build_stt, build_tts

OPENROUTER = {
    "LLM_PROVIDER": "openrouter",
    "STT_PROVIDER": "openrouter",
    "TTS_PROVIDER": "openrouter",
    "OPENROUTER_API_KEY": "sk-or-test-not-real",
}


def or_cfg(base_env, **env):
    cfg = load_config({**base_env, **OPENROUTER, **env})
    cfg.validate()
    return cfg


def test_openrouter_model_prefix():
    assert openrouter_model("gpt-4.1-mini") == "openai/gpt-4.1-mini"
    assert openrouter_model("google/gemini-2.5-flash-tts") == "google/gemini-2.5-flash-tts"


def test_openrouter_needs_only_its_key(base_env):
    cfg = or_cfg(base_env, OPENAI_API_KEY="")
    assert cfg.required_providers() == {"openrouter"}
    assert cfg.summary()["OPENROUTER_API_KEY"] != "sk-or-test-not-real"  # đã che


def test_missing_openrouter_key_is_reported(base_env):
    cfg = load_config({**base_env, **OPENROUTER, "OPENROUTER_API_KEY": ""})
    with pytest.raises(ConfigError, match="OPENROUTER_API_KEY"):
        cfg.validate()


def test_default_models_keep_the_openai_ones(base_env):
    cfg = or_cfg(base_env, LLM_MODEL="", STT_MODEL="", TTS_MODEL="")
    assert cfg.model_for("llm") == "gpt-4.1-mini"
    assert cfg.model_for("stt") == "gpt-4o-mini-transcribe"
    assert cfg.model_for("tts") == "google/gemini-3.8-flash-lite-tts"


def test_services_point_to_openrouter(base_env):
    cfg = or_cfg(
        base_env,
        LLM_MODEL="gpt-4.1-mini",
        STT_MODEL="gpt-4o-mini-transcribe",
        TTS_MODEL="gpt-audio-mini",
    )
    llm, stt, tts = build_llm(cfg, "prompt"), build_stt(cfg), build_tts(cfg)
    assert isinstance(tts, OpenRouterTTSService)
    for service in (llm, stt, tts):
        assert str(service._client.base_url).rstrip("/") == OPENROUTER_BASE_URL
    assert llm._settings.model == "openai/gpt-4.1-mini"
    assert stt._settings.model == "openai/gpt-4o-mini-transcribe"
    assert tts._settings.model == "openai/gpt-audio-mini"
    assert tts._settings.voice == "marin"


def test_llm_base_url_still_overrides(base_env):
    cfg = or_cfg(base_env, LLM_BASE_URL="https://example.test/v1")
    assert str(build_llm(cfg, "p")._client.base_url).rstrip("/") == "https://example.test/v1"


# ------------------------------------------------------------------ TTS stream
class _FakeStream:
    def __init__(self, parts):
        self._parts = parts

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for part in self._parts:
            delta = SimpleNamespace(audio=part)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _tts_with(base_env, monkeypatch, create):
    tts = build_tts(or_cfg(base_env, TTS_MODEL="gpt-audio-mini", TTS_INSTRUCTIONS="Đọc chậm."))
    assert tts.chat_audio
    monkeypatch.setattr(tts._client.chat.completions, "create", create)

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(tts, "start_tts_usage_metrics", noop)
    monkeypatch.setattr(tts, "stop_ttfb_metrics", noop)
    return tts


async def _collect(tts):
    return [frame async for frame in tts.run_tts("Xin chào", "ctx")]


async def test_tts_streams_pcm_frames(base_env, monkeypatch):
    pcm = bytes(range(10))
    parts = [
        {"data": base64.b64encode(pcm[:3]).decode()},  # byte lẻ phải chờ đoạn sau
        {"transcript": "Xin"},
        {"data": base64.b64encode(pcm[3:]).decode()},
    ]
    seen = {}

    async def create(**kwargs):
        seen.update(kwargs)
        return _FakeStream(parts)

    frames = await _collect(_tts_with(base_env, monkeypatch, create))
    audio = [f for f in frames if isinstance(f, TTSAudioRawFrame)]
    assert b"".join(f.audio for f in audio) == pcm
    assert all(len(f.audio) % 2 == 0 for f in audio)
    assert seen["modalities"] == ["text", "audio"]
    assert seen["audio"] == {"voice": "marin", "format": "pcm16"}
    assert seen["stream"] is True
    system, user = seen["messages"]
    assert "exactly as written" in system["content"] and "Đọc chậm." in system["content"]
    assert user == {"role": "user", "content": "Xin chào"}


async def test_tts_api_error_becomes_error_frame(base_env, monkeypatch):
    async def create(**kwargs):
        raise APIConnectionError(request=httpx.Request("POST", OPENROUTER_BASE_URL))

    frames = await _collect(_tts_with(base_env, monkeypatch, create))
    assert len(frames) == 1 and isinstance(frames[0], ErrorFrame)


class _FakeSpeech:
    def __init__(self, body: bytes):
        self._body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def iter_bytes(self, size):
        for i in range(0, len(self._body), 3):  # cắt lẻ để thử ghép byte
            yield self._body[i : i + 3]


async def test_pure_tts_model_uses_audio_speech(base_env, monkeypatch):
    tts = build_tts(or_cfg(base_env, TTS_VOICE="Kore"))
    assert tts._settings.model == "google/gemini-3.8-flash-lite-tts" and not tts.chat_audio
    pcm, seen = bytes(range(12)), {}

    def create(**kwargs):
        seen.update(kwargs)
        return _FakeSpeech(pcm)

    monkeypatch.setattr(tts._client.audio.speech.with_streaming_response, "create", create)

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(tts, "start_tts_usage_metrics", noop)
    monkeypatch.setattr(tts, "stop_ttfb_metrics", noop)
    frames = await _collect(tts)
    assert b"".join(f.audio for f in frames) == pcm
    assert all(len(f.audio) % 2 == 0 for f in frames)
    assert seen == {
        "model": "google/gemini-3.8-flash-lite-tts",
        "voice": "Kore",
        "input": "Xin chào",
        "response_format": "pcm",
    }


# ------------------------------------------------------------------ check --online
def test_ping_openrouter_uses_key_endpoint(base_env, monkeypatch):
    calls = []

    def fake_get(url, headers, timeout):
        calls.append((url, headers))
        return SimpleNamespace(status_code=401)

    monkeypatch.setattr("httpx.get", fake_get)
    ok, detail = cli.ping_provider(or_cfg(base_env), "openrouter")
    assert not ok and "401" in detail
    assert calls[0][0] == f"{OPENROUTER_BASE_URL}/key"
    assert calls[0][1]["Authorization"] == "Bearer sk-or-test-not-real"
