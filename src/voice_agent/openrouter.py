"""TTS qua OpenRouter, hai đường gọi tuỳ ``TTS_MODEL``.

- Model TTS thuần (vd ``google/gemini-3.8-flash-lite-tts``): ``/audio/speech``, PCM 24 kHz. Chỉ đọc
  đúng chữ được đưa, nên là lựa chọn chốt ở CP5.
- Model hội thoại có đầu ra âm thanh (tên chứa ``gpt-audio``): chat completions stream với
  ``modalities=["text", "audio"]`` kèm chỉ dẫn đọc nguyên văn, giống ``OpenAIRealtimeTTSService``.
  Ở CP5, ``gpt-audio-mini`` đọc xong còn tự nói thêm câu bịa (EVALUATION mục 4), nên chỉ giữ để so.
LLM và STT không cần service riêng: OpenRouter tương thích API OpenAI, chỉ đổi ``base_url``.
"""

from __future__ import annotations

import base64
from collections.abc import AsyncGenerator
from typing import Any

from openai import APIError
from pipecat.frames.frames import ErrorFrame, Frame, TTSAudioRawFrame
from pipecat.services.openai.tts import OPENAI_REALTIME_TTS_INSTRUCTIONS, OpenAITTSService


def _audio_b64(delta: Any) -> str:
    """Phần âm thanh (base64) trong một delta; SDK để trường lạ này ở dạng dict."""
    audio = getattr(delta, "audio", None)
    if isinstance(audio, dict):
        return audio.get("data") or ""
    return getattr(audio, "data", "") or ""


class OpenRouterTTSService(OpenAITTSService):
    """``OpenAITTSService`` gọi OpenRouter: ``/audio/speech`` hoặc chat completions có âm thanh.

    Giữ client, sample rate (24 kHz) và metrics của lớp cha; nhận mọi tên giọng của model.
    """

    def tts_messages(self, text: str) -> list[dict[str, str]]:
        system = OPENAI_REALTIME_TTS_INSTRUCTIONS
        if self._settings.instructions:
            system = f"{system} {self._settings.instructions}"
        return [{"role": "system", "content": system}, {"role": "user", "content": text}]

    @property
    def chat_audio(self) -> bool:
        """True nếu model là model hội thoại có đầu ra âm thanh (gọi qua chat completions)."""
        return "gpt-audio" in str(self._settings.model)

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        speak = self._chat_audio_tts if self.chat_audio else self._speech_tts
        async for frame in speak(text, context_id):
            yield frame

    def _frame(self, pcm: bytes, context_id: str) -> TTSAudioRawFrame:
        return TTSAudioRawFrame(pcm, self.sample_rate, 1, context_id=context_id)

    async def _speech_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        try:
            async with self._client.audio.speech.with_streaming_response.create(
                model=self._settings.model,
                voice=self._settings.voice,
                input=text,
                response_format="pcm",
            ) as r:
                await self.start_tts_usage_metrics(text)
                pending = b""
                async for chunk in r.iter_bytes(self.chunk_size):
                    pending += chunk
                    cut = len(pending) - len(pending) % 2
                    if cut:
                        await self.stop_ttfb_metrics()
                        yield self._frame(pending[:cut], context_id)
                        pending = pending[cut:]
        except APIError as exc:
            yield ErrorFrame(error=f"OpenRouter TTS lỗi: {exc}")

    async def _chat_audio_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        try:
            stream = await self._client.chat.completions.create(
                model=self._settings.model,
                modalities=["text", "audio"],
                audio={"voice": self._settings.voice, "format": "pcm16"},
                messages=self.tts_messages(text),
                stream=True,
            )
            await self.start_tts_usage_metrics(text)
            pending = b""  # giữ byte lẻ để mỗi frame là số nguyên mẫu 16-bit
            async for chunk in stream:
                for choice in chunk.choices:
                    data = _audio_b64(choice.delta)
                    if not data:
                        continue
                    pending += base64.b64decode(data)
                    cut = len(pending) - len(pending) % 2
                    if cut:
                        await self.stop_ttfb_metrics()
                        yield self._frame(pending[:cut], context_id)
                        pending = pending[cut:]
        except APIError as exc:
            yield ErrorFrame(error=f"OpenRouter TTS lỗi: {exc}")
