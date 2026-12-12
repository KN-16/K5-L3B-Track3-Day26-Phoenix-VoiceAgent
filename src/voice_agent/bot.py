"""Voice agent hỏi đáp — pipeline Pipecat.

    Mic ─► transport.input ─► STT ─► user aggregator ─► LLM (+tool search_knowledge)
         ─► TTS ─► transport.output ─► Loa
                                   └─► assistant aggregator (lưu lịch sử hội thoại)

Chạy:  voice-agent run      (hoặc: python -m voice_agent.bot)
Mở:    http://localhost:7860/client

Bài nâng cao: A) KB_RETRIEVAL_MODE keyword/embedding/hybrid, B) tool get_academic_schedule +
get_current_time, C) LatencyObserver ghi latency từng lượt vào transcript, D) im lặng quá
USER_IDLE_TIMEOUT_SECS thì hỏi lại, lần hai thì chào và kết thúc.

E) PIPELINE_MODE=realtime: một model OpenAI Realtime thay STT + LLM + TTS::

    Mic ─► transport.input ─► user aggregator (VAD) ─► OpenAI Realtime (+3 tool) ─► transport.output
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable, Sequence

from loguru import logger
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import (
    EndFrame,
    Frame,
    LLMMessagesAppendFrame,
    LLMRunFrame,
    TTSSpeakFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.turns.user_mute.always_user_mute_strategy import AlwaysUserMuteStrategy
from pipecat.workers.runner import WorkerRunner

from .config import AgentConfig, load_config, redact_secrets
from .knowledge import load_knowledge_base
from .latency import LatencyObserver
from .prompts import IDLE_GOODBYE, IDLE_PROMPT, SAY_VERBATIM, build_system_prompt
from .schedule import AcademicSchedule
from .services import build_vad, build_voice_services
from .tools import (
    GET_ACADEMIC_SCHEDULE,
    GET_CURRENT_TIME,
    SEARCH_KNOWLEDGE,
    current_time_tool_schema,
    knowledge_tool_schema,
    make_current_time_handler,
    make_knowledge_handler,
    make_schedule_handler,
    schedule_tool_schema,
)
from .transcript import TranscriptLogger


class UserIdleHandler:
    """Bài nâng cao D: im lặng lần 1 thì hỏi lại, lần 2 thì chào tạm biệt rồi kết thúc phiên.

    Pipecat chỉ bấm giờ im lặng sau khi bot nói xong và bấm lại mỗi lần bot nói tiếp, nên ở đây
    chỉ cần đếm số lần im lặng liên tiếp; người dùng nói lại thì ``reset()`` về 0.

    Bài nâng cao E: chế độ realtime không có TTS riêng, nên câu nhắc và câu chào được gửi thành
    chỉ dẫn cho model realtime đọc; EndFrame chỉ gửi sau khi bot nói xong câu chào
    (``on_assistant_turn_stopped``), vì model trả lời bất đồng bộ.
    """

    def __init__(
        self,
        cfg: AgentConfig,
        transcript: TranscriptLogger,
        queue_frames: Callable[[Sequence[Frame]], Awaitable[None]],
    ):
        self._prompt = IDLE_PROMPT.get(cfg.language, IDLE_PROMPT["en"])
        self._goodbye = IDLE_GOODBYE.get(cfg.language, IDLE_GOODBYE["en"])
        self._timeout = cfg.user_idle_timeout_secs
        self._transcript = transcript
        self._queue_frames = queue_frames
        self._realtime = cfg.pipeline_mode == "realtime"
        self._end_after_reply = False
        self.count = 0
        self.ended = False

    def reset(self) -> None:
        self.count = 0

    async def on_idle(self) -> None:
        if self.ended:
            return
        self.count += 1
        action = "prompt" if self.count == 1 else "end"
        self._transcript.write(
            "event", "user_idle", count=self.count, action=action, timeout_s=self._timeout
        )
        # TTSSpeakFrame tự thêm câu nói vào context và transcript (on_assistant_turn_stopped).
        if action == "prompt":
            await self._queue_frames([self._say(self._prompt)])
            return
        self.ended = True
        if self._realtime:
            self._end_after_reply = True
            await self._queue_frames([self._say(self._goodbye)])
            return
        # EndFrame đi sau câu chào trong pipeline nên bot nói hết câu rồi mới kết thúc phiên.
        await self._queue_frames([TTSSpeakFrame(self._goodbye), EndFrame()])

    async def on_assistant_turn_stopped(self) -> None:
        """Realtime: bot vừa nói xong câu chào tạm biệt thì mới kết thúc phiên."""
        if self._end_after_reply:
            self._end_after_reply = False
            await self._queue_frames([EndFrame()])

    def _say(self, text: str) -> Frame:
        if not self._realtime:
            return TTSSpeakFrame(text)
        instruction = {"role": "developer", "content": SAY_VERBATIM.format(text=text)}
        return LLMMessagesAppendFrame(messages=[instruction], run_llm=True)


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments, cfg: AgentConfig):
    session_id = uuid.uuid4().hex[:8]
    transcript = TranscriptLogger(session_id)
    # Chế độ embedding gọi API khi tạo KB: chạy trong thread để không chặn event loop.
    kb = await asyncio.to_thread(load_knowledge_base, cfg)
    schedule = AcademicSchedule.from_file(cfg.schedule_path) if cfg.schedule_path else None
    logger.info("Session {} | KB {} mục | {}", session_id, len(kb), cfg.summary())
    logger.info(
        "Retrieval đang dùng: {} | lịch học vụ: {}",
        kb.mode,
        f"{len(schedule)} mốc" if schedule else "tắt",
    )

    # Bài nâng cao E: realtime thì stt = tts = None, model realtime tự nghe và tự nói.
    realtime = cfg.pipeline_mode == "realtime"
    stt, llm, tts = build_voice_services(cfg, build_system_prompt(cfg))
    llm.register_function(SEARCH_KNOWLEDGE, make_knowledge_handler(kb, cfg, transcript))
    tools = [knowledge_tool_schema()]
    if schedule is not None:
        llm.register_function(GET_ACADEMIC_SCHEDULE, make_schedule_handler(schedule, transcript))
        llm.register_function(GET_CURRENT_TIME, make_current_time_handler(schedule, transcript))
        tools += [schedule_tool_schema(), current_time_tool_schema()]

    context = LLMContext(tools=ToolsSchema(standard_tools=tools))
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=build_vad(cfg),
            # Không cho chen ngang: tắt mic phía agent trong lúc bot đang nói.
            user_mute_strategies=[] if cfg.allow_interruptions else [AlwaysUserMuteStrategy()],
            # Bài nâng cao D: im lặng quá N giây thì phát sự kiện on_user_turn_idle (0 = tắt).
            user_idle_timeout=cfg.user_idle_timeout_secs,
        ),
    )

    stages = [
        transport.input(),
        stt,
        user_aggregator,
        llm,
        tts,
        transport.output(),
        assistant_aggregator,
    ]
    pipeline = Pipeline([stage for stage in stages if stage is not None])

    worker = PipelineWorker(
        pipeline,
        # enable_metrics: log TTFB/processing time của STT, LLM, TTS -> dùng cho bảng latency.
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        # Bài nâng cao C: đo latency từng lượt (ngừng nói → bot phát tiếng), ghi vào transcript.
        observers=[LatencyObserver(transcript)],
    )
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)
    idle = UserIdleHandler(cfg, transcript, worker.queue_frames)

    @user_aggregator.event_handler("on_user_turn_started")
    async def on_user_turn_started(aggregator, strategy):
        idle.reset()

    @user_aggregator.event_handler("on_user_turn_idle")
    async def on_user_turn_idle(aggregator):
        await idle.on_idle()

    @user_aggregator.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message):
        transcript.write("user", message.content)

    if realtime:
        # Realtime: lúc hết lượt message.content còn là None; câu người dùng (bản chép phụ của
        # OpenAI) chỉ được chốt khi bot bắt đầu trả lời.
        @user_aggregator.event_handler("on_user_turn_message_added")
        async def on_user_turn_message_added(aggregator, message):
            transcript.write("user", message.content)

    greeting_pending = realtime and bool(cfg.greeting)

    @assistant_aggregator.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message):
        nonlocal greeting_pending
        extra = {"greeting": True} if greeting_pending and message.content else {}
        if extra:
            greeting_pending = False
        transcript.write("assistant", message.content, interrupted=message.interrupted, **extra)
        await idle.on_assistant_turn_stopped()

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        if cfg.greeting and realtime:
            # Không có TTS riêng: nhờ model realtime đọc câu chào (transcript ghi khi nói xong).
            context.add_message(
                {"role": "developer", "content": SAY_VERBATIM.format(text=cfg.greeting)}
            )
            await worker.queue_frames([LLMRunFrame()])
        elif cfg.greeting:
            context.add_message({"role": "assistant", "content": cfg.greeting})
            transcript.write("assistant", cfg.greeting, greeting=True)
            # Câu chào đã có trong context và transcript ở trên: append_to_context=False để
            # aggregator không ghi thêm lần nữa (trước đây transcript bị lặp câu chào).
            await worker.queue_frames([TTSSpeakFrame(cfg.greeting, append_to_context=False)])
        else:
            context.add_message(
                {"role": "developer", "content": "Hãy chào và giới thiệu bản thân trong một câu."}
            )
            await worker.queue_frames([LLMRunFrame()])

    @worker.event_handler("on_pipeline_error")
    async def on_pipeline_error(worker, frame):
        # Failure policy: lỗi provider (401, 429, timeout) ghi vào transcript, đã che key.
        source = frame.processor.name if frame.processor else "pipeline"
        transcript.write(
            "event", "provider_error", source=source, error=redact_secrets(str(frame.error))[:300]
        )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected")

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected — transcript: {}", transcript.path)
        await runner.cancel()

    await runner.run()
    logger.info("Session {} kết thúc — transcript: {}", session_id, transcript.path)


async def bot(runner_args: RunnerArguments):
    """Entry point mà Pipecat runner gọi cho mỗi phiên kết nối."""
    cfg = load_config()
    cfg.validate()
    transport_params = {
        "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    }
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args, cfg)


if __name__ == "__main__":
    # Pipecat runner nạp .env với override=True khi import, làm mất biến đặt trên dòng lệnh
    # (vd: KNOWLEDGE_PATH=... voice-agent run). Khôi phục để biến shell luôn được ưu tiên.
    shell_env = dict(os.environ)
    from pipecat.runner.run import main

    os.environ.update(shell_env)
    main()
