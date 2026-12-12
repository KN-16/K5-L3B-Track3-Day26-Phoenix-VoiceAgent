"""Factory tạo service STT / LLM / TTS / VAD từ AgentConfig.

Muốn thêm provider mới: thêm nhánh trong hàm tương ứng, thêm tên vào
``*_PROVIDERS`` trong config.py, thêm API key vào ``API_KEY_ENV`` và viết test.
Constructor của Pipecat không mở kết nối mạng, nên test được với key giả.

Bài nâng cao E: ``build_realtime_llm`` (OpenAI Realtime speech-to-speech) và
``build_voice_services`` chọn bộ service theo ``PIPELINE_MODE``.

Provider ``openrouter``: cùng model OpenAI gọi qua OpenRouter (LLM, STT đổi ``base_url``; TTS dùng
``OpenRouterTTSService``).
"""

from __future__ import annotations

from typing import Any

from .config import OPENROUTER_BASE_URL, AgentConfig, openrouter_model


def _language(code: str):
    from pipecat.transcriptions.language import Language

    return Language(code)


def _drop_empty(**kwargs: Any) -> dict[str, Any]:
    return {k: v for k, v in kwargs.items() if v not in (None, "")}


def build_stt(cfg: AgentConfig):
    model = cfg.model_for("stt")
    if cfg.stt_provider == "openai":
        from pipecat.services.openai.stt import OpenAISTTService

        return OpenAISTTService(
            api_key=cfg.api_key("openai"),
            settings=OpenAISTTService.Settings(
                **_drop_empty(model=model, language=_language(cfg.language))
            ),
        )
    if cfg.stt_provider == "deepgram":
        from pipecat.services.deepgram.stt import DeepgramSTTService

        return DeepgramSTTService(
            api_key=cfg.api_key("deepgram"),
            settings=DeepgramSTTService.Settings(
                **_drop_empty(model=model, language=_language(cfg.language))
            ),
        )
    if cfg.stt_provider == "openrouter":
        from pipecat.services.openai.stt import OpenAISTTService

        return OpenAISTTService(
            api_key=cfg.api_key("openrouter"),
            base_url=OPENROUTER_BASE_URL,
            settings=OpenAISTTService.Settings(
                model=openrouter_model(model), language=_language(cfg.language)
            ),
        )
    raise ValueError(f"STT provider không hỗ trợ: {cfg.stt_provider}")


def build_llm(cfg: AgentConfig, system_instruction: str):
    common = _drop_empty(
        model=cfg.model_for("llm"),
        system_instruction=system_instruction,
        temperature=cfg.llm_temperature,
        max_tokens=cfg.llm_max_tokens,
    )
    if cfg.llm_provider == "openai":
        from pipecat.services.openai.llm import OpenAILLMService

        return OpenAILLMService(
            **_drop_empty(api_key=cfg.api_key("openai"), base_url=cfg.llm_base_url),
            settings=OpenAILLMService.Settings(**common),
        )
    if cfg.llm_provider == "anthropic":
        from pipecat.services.anthropic.llm import AnthropicLLMService

        return AnthropicLLMService(
            api_key=cfg.api_key("anthropic"),
            settings=AnthropicLLMService.Settings(**common),
        )
    if cfg.llm_provider == "openrouter":
        from pipecat.services.openai.llm import OpenAILLMService

        return OpenAILLMService(
            api_key=cfg.api_key("openrouter"),
            base_url=cfg.llm_base_url or OPENROUTER_BASE_URL,
            settings=OpenAILLMService.Settings(
                **{**common, "model": openrouter_model(cfg.model_for("llm"))}
            ),
        )
    raise ValueError(f"LLM provider không hỗ trợ: {cfg.llm_provider}")


def build_tts(cfg: AgentConfig):
    model = cfg.model_for("tts")
    if cfg.tts_provider == "openai":
        from pipecat.services.openai.tts import OpenAIRealtimeTTSService

        return OpenAIRealtimeTTSService(
            api_key=cfg.api_key("openai"),
            settings=OpenAIRealtimeTTSService.Settings(
                **_drop_empty(
                    model=model,
                    voice=cfg.tts_voice,
                    language=_language(cfg.language),
                    speed=cfg.tts_speed,
                    instructions=cfg.tts_instructions,
                )
            ),
        )
    if cfg.tts_provider == "cartesia":
        from pipecat.services.cartesia.tts import CartesiaTTSService

        return CartesiaTTSService(
            api_key=cfg.api_key("cartesia"),
            settings=CartesiaTTSService.Settings(
                **_drop_empty(model=model, voice=cfg.tts_voice, language=_language(cfg.language))
            ),
        )
    if cfg.tts_provider == "openrouter":
        from .openrouter import OpenRouterTTSService

        return OpenRouterTTSService(
            api_key=cfg.api_key("openrouter"),
            base_url=OPENROUTER_BASE_URL,
            settings=OpenRouterTTSService.Settings(
                **_drop_empty(
                    model=openrouter_model(model),
                    voice=cfg.tts_voice,
                    language=_language(cfg.language),
                    instructions=cfg.tts_instructions,
                )
            ),
        )
    raise ValueError(f"TTS provider không hỗ trợ: {cfg.tts_provider}")


def build_vad(cfg: AgentConfig):
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.audio.vad.vad_analyzer import VADParams

    return SileroVADAnalyzer(
        params=VADParams(confidence=cfg.vad_confidence, stop_secs=cfg.vad_stop_secs)
    )


# ------------------------------------------------------ bài nâng cao E: speech-to-speech
# Model chép lời phụ khi STT_PROVIDER không phải openai (realtime chỉ chép được bằng OpenAI).
REALTIME_TRANSCRIPTION_FALLBACK = "gpt-4o-mini-transcribe"


def realtime_transcription_model(cfg: AgentConfig) -> str:
    """Model chép lời người dùng ra transcript. Model realtime nghe thẳng âm thanh, không đọc nó."""
    if cfg.stt_provider == "openai":
        return cfg.model_for("stt") or REALTIME_TRANSCRIPTION_FALLBACK
    return REALTIME_TRANSCRIPTION_FALLBACK


def build_realtime_llm(cfg: AgentConfig, system_instruction: str):
    """Một model OpenAI Realtime thay cả STT, LLM và TTS của pipeline cascade.

    - ``turn_detection=False``: lượt nói do Silero VAD + smart-turn cục bộ chốt giống cascade, nên
      ``LatencyObserver`` đo cùng mốc và ``USER_IDLE_TIMEOUT_SECS``, barge-in vẫn chạy như cũ.
    - Giọng và tốc độ lấy từ ``TTS_VOICE``, ``TTS_SPEED`` để nghe cùng giọng với cascade.
    - Không đặt ``max_output_tokens`` từ ``LLM_MAX_TOKENS``: token đầu ra gồm cả token âm thanh,
      giới hạn 150 sẽ cắt cụt câu nói. Độ dài câu trả lời do system prompt (tối đa 3 câu) giữ.
    """
    from pipecat.services.openai.realtime.events import (
        AudioConfiguration,
        AudioInput,
        AudioOutput,
        InputAudioTranscription,
        SessionProperties,
    )
    from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService

    session = SessionProperties(
        output_modalities=["audio"],
        audio=AudioConfiguration(
            input=AudioInput(
                turn_detection=False,
                transcription=InputAudioTranscription(
                    model=realtime_transcription_model(cfg), language=cfg.language
                ),
            ),
            output=AudioOutput(voice=cfg.tts_voice, speed=cfg.tts_speed),
        ),
    )
    return OpenAIRealtimeLLMService(
        api_key=cfg.api_key("openai"),
        settings=OpenAIRealtimeLLMService.Settings(
            model=cfg.realtime_model,
            system_instruction=system_instruction,
            session_properties=session,
        ),
    )


def build_voice_services(cfg: AgentConfig, system_instruction: str):
    """Trả ``(stt, llm, tts)`` theo ``PIPELINE_MODE``; realtime thì ``stt`` và ``tts`` là None.

    ``bot.py`` bỏ các khâu None khỏi pipeline, phần còn lại (transport, VAD, tool, aggregator,
    observer) giữ nguyên cho cả hai chế độ.
    """
    if cfg.pipeline_mode == "realtime":
        return None, build_realtime_llm(cfg, system_instruction), None
    if cfg.pipeline_mode == "cascade":
        return build_stt(cfg), build_llm(cfg, system_instruction), build_tts(cfg)
    raise ValueError(f"PIPELINE_MODE không hỗ trợ: {cfg.pipeline_mode}")
