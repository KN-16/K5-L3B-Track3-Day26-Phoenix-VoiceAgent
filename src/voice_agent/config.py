"""Cấu hình agent đọc từ biến môi trường (.env).

Module này thuần Python, không import Pipecat, để test nhanh và không cần mạng.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

LLM_PROVIDERS = ("openai", "anthropic", "openrouter")
STT_PROVIDERS = ("openai", "deepgram", "openrouter")
TTS_PROVIDERS = ("openai", "cartesia", "openrouter")
# OpenRouter: một key gọi các model OpenAI qua API tương thích OpenAI (tên model thêm "openai/").
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# Bài nâng cao A: cách tìm trong knowledge base. "keyword" chạy offline nên là mặc định (CI).
KB_RETRIEVAL_MODES = ("keyword", "embedding", "hybrid")
# Bài nâng cao D: USER_IDLE_TIMEOUT_SECS = 0 (tắt) hoặc nằm trong khoảng này.
IDLE_TIMEOUT_RANGE = (5.0, 120.0)
# Bài nâng cao E: cascade (STT → LLM → TTS, mặc định) | realtime (một model speech-to-speech).
PIPELINE_MODES = ("cascade", "realtime")
DEFAULT_REALTIME_MODEL = "gpt-realtime-2.1-mini"

# Provider -> biến môi trường chứa API key.
API_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepgram": "DEEPGRAM_API_KEY",
    "cartesia": "CARTESIA_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}

DEFAULT_MODELS = {
    ("llm", "openai"): "gpt-4.1-mini",
    ("llm", "anthropic"): "",  # để Pipecat chọn mặc định
    ("stt", "openai"): "gpt-4o-transcribe",
    ("stt", "deepgram"): "nova-3",
    ("tts", "openai"): "gpt-realtime-2.1-mini",
    ("tts", "cartesia"): "",  # để Pipecat chọn mặc định
    ("llm", "openrouter"): "gpt-4.1-mini",
    ("stt", "openrouter"): "gpt-4o-mini-transcribe",
    ("tts", "openrouter"): "google/gemini-3.8-flash-lite-tts",  # giọng vd TTS_VOICE=Kore
}

PLACEHOLDER_KEYS = {"", "sk-replace_me", "replace_me"}


def openrouter_model(name: str) -> str:
    """Tên model trên OpenRouter: giữ nguyên nếu đã có tiền tố, không thì thêm openai/."""
    return name if "/" in name else f"openai/{name}"


class ConfigError(ValueError):
    """Cấu hình không hợp lệ. Thông báo liệt kê mọi lỗi tìm thấy."""


@dataclass(frozen=True)
class AgentConfig:
    agent_name: str = "Trợ lý Day 26"
    language: str = "vi"
    greeting: str = ""
    persona: str = ""

    knowledge_path: Path = PROJECT_ROOT / "knowledge" / "faq.md"
    kb_top_k: int = 3
    kb_min_score: float = 0.2
    # Bài nâng cao A: keyword | embedding | hybrid. Cache nằm trong logs/ (đã gitignore).
    kb_retrieval_mode: str = "keyword"
    embedding_model: str = "text-embedding-3-small"
    embedding_cache_path: Path = PROJECT_ROOT / "logs" / "embedding-cache.json"
    # Bài nâng cao B: lịch học vụ cho tool thứ hai. None = tắt tool lịch và tool giờ hiện tại.
    schedule_path: Path | None = PROJECT_ROOT / "knowledge" / "schedule.json"

    llm_provider: str = "openai"
    llm_model: str = ""
    llm_base_url: str = ""
    llm_temperature: float = 0.3
    llm_max_tokens: int = 300

    stt_provider: str = "openai"
    stt_model: str = ""

    tts_provider: str = "openai"
    tts_model: str = ""
    tts_voice: str = "marin"
    tts_speed: float = 1.0
    tts_instructions: str = ""

    vad_stop_secs: float = 0.2
    vad_confidence: float = 0.7
    allow_interruptions: bool = True
    # Bài nâng cao D: im lặng bao nhiêu giây thì bot hỏi lại (lần 2 thì chào và kết thúc). 0 = tắt.
    user_idle_timeout_secs: float = 15.0

    # Bài nâng cao E: realtime thay STT + LLM + TTS bằng OpenAI Realtime; VAD, tool, transcript
    # và latency vẫn dùng chung với cascade để so sánh công bằng.
    pipeline_mode: str = "cascade"
    realtime_model: str = DEFAULT_REALTIME_MODEL

    api_keys: Mapping[str, str] = field(default_factory=dict, repr=False)

    # ------------------------------------------------------------------ helpers
    def model_for(self, kind: str) -> str:
        """Model đã cấu hình, hoặc mặc định theo provider."""
        explicit = getattr(self, f"{kind}_model")
        provider = getattr(self, f"{kind}_provider")
        return explicit or DEFAULT_MODELS.get((kind, provider), "")

    def required_providers(self) -> set[str]:
        if self.pipeline_mode == "realtime":
            # Model realtime nghe, nghĩ và nói trong một kết nối OpenAI: chỉ cần OPENAI_API_KEY.
            return {"openai"}
        return {self.llm_provider, self.stt_provider, self.tts_provider}

    def api_key(self, provider: str) -> str:
        return self.api_keys.get(provider, "")

    def validate(self) -> None:
        """Ném ConfigError nếu cấu hình sai. Gom hết lỗi vào một thông báo."""
        errors: list[str] = []
        _check_choice(errors, "LLM_PROVIDER", self.llm_provider, LLM_PROVIDERS)
        _check_choice(errors, "STT_PROVIDER", self.stt_provider, STT_PROVIDERS)
        _check_choice(errors, "TTS_PROVIDER", self.tts_provider, TTS_PROVIDERS)
        _check_range(errors, "LLM_TEMPERATURE", self.llm_temperature, 0.0, 2.0)
        _check_range(errors, "LLM_MAX_TOKENS", self.llm_max_tokens, 16, 4096)
        _check_range(errors, "TTS_SPEED", self.tts_speed, 0.25, 1.5)
        _check_range(errors, "VAD_STOP_SECS", self.vad_stop_secs, 0.1, 3.0)
        _check_range(errors, "VAD_CONFIDENCE", self.vad_confidence, 0.0, 1.0)
        _check_range(errors, "KB_TOP_K", self.kb_top_k, 1, 20)
        _check_range(errors, "KB_MIN_SCORE", self.kb_min_score, 0.0, 1.0)
        _check_choice(errors, "KB_RETRIEVAL_MODE", self.kb_retrieval_mode, KB_RETRIEVAL_MODES)
        lo, hi = IDLE_TIMEOUT_RANGE
        if self.user_idle_timeout_secs != 0 and not lo <= self.user_idle_timeout_secs <= hi:
            errors.append(
                f"USER_IDLE_TIMEOUT_SECS={self.user_idle_timeout_secs} phải là 0 (tắt) "
                f"hoặc nằm trong [{lo}, {hi}]"
            )
        _check_choice(errors, "PIPELINE_MODE", self.pipeline_mode, PIPELINE_MODES)
        if self.pipeline_mode == "realtime" and not self.realtime_model.strip():
            errors.append("REALTIME_MODEL không được để trống khi PIPELINE_MODE=realtime")

        if not self.agent_name.strip():
            errors.append("AGENT_NAME không được để trống")
        if not self.knowledge_path.is_file():
            errors.append(f"KNOWLEDGE_PATH không tồn tại: {self.knowledge_path}")
        if self.schedule_path is not None and not self.schedule_path.is_file():
            errors.append(f"SCHEDULE_PATH không tồn tại: {self.schedule_path}")
        if self.tts_provider == "cartesia" and not _looks_like_uuid(self.tts_voice):
            errors.append("TTS_VOICE với cartesia phải là voice id dạng UUID")

        for provider in sorted(self.required_providers()):
            env_name = API_KEY_ENV.get(provider)
            if env_name and self.api_key(provider).strip() in PLACEHOLDER_KEYS:
                errors.append(f"Thiếu {env_name} (provider '{provider}' đang được dùng)")

        if errors:
            raise ConfigError("Cấu hình không hợp lệ:\n  - " + "\n  - ".join(errors))

    def summary(self) -> dict[str, str]:
        """Bảng tóm tắt để in ra màn hình — key đã được che."""
        return {
            "agent": f"{self.agent_name} ({self.language})",
            "pipeline": self.pipeline_mode
            + (f" (openai:{self.realtime_model})" if self.pipeline_mode == "realtime" else ""),
            "knowledge": str(self.knowledge_path),
            "kb params": f"top_k={self.kb_top_k}, min_score={self.kb_min_score}",
            "retrieval": self.kb_retrieval_mode
            + ("" if self.kb_retrieval_mode == "keyword" else f" ({self.embedding_model})"),
            "schedule": str(self.schedule_path) if self.schedule_path else "tắt",
            "llm": f"{self.llm_provider}:{self.model_for('llm') or 'default'}"
            + (f" @ {self.llm_base_url}" if self.llm_base_url else ""),
            "llm params": f"temperature={self.llm_temperature}, max_tokens={self.llm_max_tokens}",
            "stt": f"{self.stt_provider}:{self.model_for('stt') or 'default'}",
            "tts": f"{self.tts_provider}:{self.model_for('tts') or 'default'} "
            f"voice={self.tts_voice} speed={self.tts_speed}",
            "vad": f"stop_secs={self.vad_stop_secs}, confidence={self.vad_confidence}",
            "interruptions": str(self.allow_interruptions),
            "idle timeout": f"{self.user_idle_timeout_secs}s"
            if self.user_idle_timeout_secs
            else "tắt",
            **{
                API_KEY_ENV[p]: mask_secret(self.api_key(p))
                for p in sorted(self.required_providers())
            },
        }


# ---------------------------------------------------------------------- loading
def load_config(env: Mapping[str, str] | None = None) -> AgentConfig:
    """Đọc cấu hình từ ``env`` (mặc định: os.environ sau khi nạp .env)."""
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_ROOT / ".env", override=False)
        env = os.environ

    def get(name: str, default: str = "") -> str:
        return env.get(name, default).strip()

    errors: list[str] = []
    knowledge = Path(get("KNOWLEDGE_PATH", "knowledge/faq.md"))
    if not knowledge.is_absolute():
        knowledge = PROJECT_ROOT / knowledge

    cfg = AgentConfig(
        agent_name=get("AGENT_NAME", "Trợ lý Day 26"),
        language=get("AGENT_LANGUAGE", "vi") or "vi",
        greeting=get("AGENT_GREETING"),
        persona=get("AGENT_PERSONA"),
        knowledge_path=knowledge,
        kb_top_k=_parse(errors, "KB_TOP_K", get("KB_TOP_K", "3"), int),
        kb_min_score=_parse(errors, "KB_MIN_SCORE", get("KB_MIN_SCORE", "0.2"), float),
        kb_retrieval_mode=get("KB_RETRIEVAL_MODE", "keyword").lower() or "keyword",
        embedding_model=get("EMBEDDING_MODEL") or "text-embedding-3-small",
        embedding_cache_path=_project_path(
            get("EMBEDDING_CACHE_PATH") or "logs/embedding-cache.json"
        ),
        # Biến có mặt nhưng để trống (SCHEDULE_PATH=) nghĩa là tắt tool lịch học vụ.
        schedule_path=_optional_project_path(get("SCHEDULE_PATH", "knowledge/schedule.json")),
        llm_provider=get("LLM_PROVIDER", "openai").lower() or "openai",
        llm_model=get("LLM_MODEL"),
        llm_base_url=get("LLM_BASE_URL"),
        llm_temperature=_parse(errors, "LLM_TEMPERATURE", get("LLM_TEMPERATURE", "0.3"), float),
        llm_max_tokens=_parse(errors, "LLM_MAX_TOKENS", get("LLM_MAX_TOKENS", "300"), int),
        stt_provider=get("STT_PROVIDER", "openai").lower() or "openai",
        stt_model=get("STT_MODEL"),
        tts_provider=get("TTS_PROVIDER", "openai").lower() or "openai",
        tts_model=get("TTS_MODEL"),
        tts_voice=get("TTS_VOICE", "marin"),
        tts_speed=_parse(errors, "TTS_SPEED", get("TTS_SPEED", "1.0"), float),
        tts_instructions=get("TTS_INSTRUCTIONS"),
        vad_stop_secs=_parse(errors, "VAD_STOP_SECS", get("VAD_STOP_SECS", "0.2"), float),
        vad_confidence=_parse(errors, "VAD_CONFIDENCE", get("VAD_CONFIDENCE", "0.7"), float),
        allow_interruptions=_parse_bool(errors, "ALLOW_INTERRUPTIONS", get("ALLOW_INTERRUPTIONS")),
        user_idle_timeout_secs=_parse(
            errors, "USER_IDLE_TIMEOUT_SECS", get("USER_IDLE_TIMEOUT_SECS", "15"), float
        ),
        pipeline_mode=get("PIPELINE_MODE", "cascade").lower() or "cascade",
        realtime_model=get("REALTIME_MODEL") or DEFAULT_REALTIME_MODEL,
        api_keys={p: get(name) for p, name in API_KEY_ENV.items()},
    )
    if errors:
        raise ConfigError("Cấu hình không hợp lệ:\n  - " + "\n  - ".join(errors))
    return cfg


def mask_secret(value: str) -> str:
    value = value.strip()
    if value in PLACEHOLDER_KEYS:
        return "<chưa đặt>"
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}…{value[-4:]}"


_KEY_IN_TEXT = re.compile(r"\b(sk|dg|ck)-[A-Za-z0-9_*\-]{3,}")


def redact_secrets(text: str) -> str:
    """Che mọi chuỗi giống API key trong thông báo lỗi (vd lỗi 401 của OpenAI có kèm key đã che)."""
    return _KEY_IN_TEXT.sub(lambda m: f"{m.group(1)}-***", text)


# ---------------------------------------------------------------------- private
def _project_path(raw: str) -> Path:
    """Đường dẫn tương đối tính từ gốc repo, giống KNOWLEDGE_PATH."""
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _optional_project_path(raw: str) -> Path | None:
    return _project_path(raw) if raw else None


def _parse(errors: list[str], name: str, raw: str, cast: type):
    try:
        return cast(raw)
    except ValueError:
        errors.append(f"{name}={raw!r} không phải {cast.__name__}")
        return cast(0)


def _parse_bool(errors: list[str], name: str, raw: str) -> bool:
    if raw == "":
        return True
    lowered = raw.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    errors.append(f"{name}={raw!r} phải là true/false")
    return True


def _check_choice(errors: list[str], name: str, value: str, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        errors.append(f"{name}={value!r} không hỗ trợ; chọn một trong {', '.join(allowed)}")


def _check_range(errors: list[str], name: str, value: float, lo: float, hi: float) -> None:
    if not lo <= value <= hi:
        errors.append(f"{name}={value} phải nằm trong [{lo}, {hi}]")


def _looks_like_uuid(value: str) -> bool:
    parts = value.split("-")
    return [len(p) for p in parts] == [8, 4, 4, 4, 12]
