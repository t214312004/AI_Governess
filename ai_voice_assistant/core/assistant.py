import os
import time
import queue
import threading
import asyncio
import logging
import math
import subprocess
import inspect
import shutil
import contextvars
from collections import deque
from concurrent.futures import Future, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, replace
from datetime import datetime

import numpy as np

from core.audio_capture import AudioCapture
from core.audio_player import AudioPlayer, PlaybackProgressSnapshot
from core.heartbeat import HeartbeatScheduler
from core.schedule_poller import SchedulePoller
from core.presence_tracker import PresenceTracker
from core.schedule_manager import ScheduleManager
from core.whiteboard_manager import (
    DEFAULT_MAX_HTML_BYTES,
    DEFAULT_MAX_IMAGE_BYTES,
    DEFAULT_MAX_IMAGE_PIXELS,
    DEFAULT_MAX_MARKDOWN_BYTES,
    WhiteboardManager,
)
from core.schedule_models import (
    RUN_STATUS_COMPLETED,
    RUN_STATUS_FAILED,
    RUN_STATUS_INTERRUPTED,
    TOOL_STATUS_UPDATED,
)
from core.transcriber import (
    BackgroundTranscriber,
    NOISY_TRANSCRIPT_PLACEHOLDER,
    NOISY_TRANSCRIPT_SYSTEM_HINT,
)
from core.wake_word import WakeWordDetector
from core.whisper_audio_archive import WhisperAudioArchive
from core.sentence_builder import SentenceBuilder
from core.state_machine import State, VoiceAssistantStateMachine
from core.pipeline.messages import TurnSource
from core.pipeline.composition import PipelineCompositionRoot
from core.pipeline.output_processor import AdaptiveChunkPolicy, LLMOutputProcessor
from llm.base_client import (
    AgentProgress,
    BaseLLMClient,
    LLMBackendUnavailableError,
    STREAM_ACTIVITY_KEEPALIVE,
    SteerResult,
)
from llm.client_factory import create_llm_client
from llm.semantic_chunker import SemanticChunker
from tts.factory import create_tts_engine
from utils.logger import get_logger, log_event, log_llm_io
from utils.startup_diagnostics import is_windows_app_control_block
from utils.value_parsing import parse_bool
from config import config

logger = get_logger(__name__)

_REQUEST_CONTEXT_GENERATION = contextvars.ContextVar(
    "voice_assistant_request_generation",
    default=None,
)
_REQUEST_CONTEXT_TURN_ID = contextvars.ContextVar(
    "voice_assistant_request_turn_id",
    default=None,
)

_INTERRUPT_CONTEXT_TTL_SECONDS = 30.0
_REQUEST_INTERRUPT_GRACE_SECONDS = 2.0
_LLM_FAILURE_WINDOW_SECONDS = 90.0
_LLM_FAILURE_THRESHOLD = 3
_LLM_CIRCUIT_COOLDOWN_SECONDS = 120.0
_SHUTDOWN_ASYNC_TIMEOUT_SECONDS = 5.0
_PREVIOUS_REQUEST_DRAIN_TIMEOUT_SECONDS = 2.5
_IDLE_LISTEN_MAX_BUFFER_SECONDS = 10.0
_LLM_CIRCUIT_OPEN_MESSAGE = "我現在連不上語言模型，先不讓你一直等，請稍後再試一次。"
_LLM_EMPTY_RESPONSE_MESSAGE = "我剛剛沒有成功產生回覆，請再試一次。"
_LLM_TIMEOUT_MESSAGE = "抱歉，連線逾時了，請再試一次喔。"
_LLM_PARTIAL_RESPONSE_TIMEOUT_MESSAGE = "我剛剛回覆到一半中斷了，請再試一次。"
_LLM_BACKEND_ERROR_MESSAGE = "抱歉，AI 後端目前連線不穩，請稍後再試一次。"
_NOISY_TRANSCRIPT_RETRY_MESSAGE = "我剛剛沒有聽清楚，請再說一次。"
_HEARTBEAT_NOP_TAG = "[HEARTBEAT_NOP]"
_HEARTBEAT_SILENT_TAG = "[HEARTBEAT_SILENT]"
_HEARTBEAT_SPEAK_MAX_CHARS = 200
_HEARTBEAT_SPEAK_MIN_INTERVAL = 1800.0
_HEARTBEAT_PREEMPT_TIMEOUT = 5.0
_HEARTBEAT_NOP_SESSION_REFRESH_THRESHOLD = 3
_HEARTBEAT_ACTIVE_START_HOUR = 8
_HEARTBEAT_ACTIVE_END_HOUR = 21
_HOT_LISTEN_AUDIO_GUARD_SECONDS = 0.45
_HOT_LISTEN_TIMEOUT_FALLBACK_SECONDS = 8.0
_HOT_LISTEN_TIMEOUT_MIN_SECONDS = 1.0
_HOT_LISTEN_TIMEOUT_MAX_SECONDS = 60.0
_MAX_PENDING_RESPONSE_WHITESPACE = 256
_TIMEOUT_PARTIAL_MIN_SECONDS = 0.5
_NO_SPEECH_TIMEOUT_FALLBACK_SECONDS = 10.0
_ENDPOINT_GRACE_FALLBACK_MS = 400.0
_ENDPOINT_GRACE_MAX_MS = 2000.0
_FALLBACK_SILENCE_DURATION_MS = 2500.0
_FALLBACK_SILENCE_RMS_THRESHOLD = 0.003
_STARTUP_LLM_TIMEOUT_SECONDS = 60.0
_STARTUP_TTS_TIMEOUT_SECONDS = 180.0
_STARTUP_STT_TIMEOUT_SECONDS = 180.0
_BACKEND_ERROR_RESPONSE_PREFIXES = (
    "error: failed to send message:",
    "error: timed out waiting for response",
    "llm backend is not ready.",
    "opencode cli backend 尚未就緒",
    "codex cli 尚未登入",
    "無法連線至本地 ai 助理",
    "無法連線至本地 Codex 助理",
    "等等哦！我還沒準備好",
)
_BACKEND_ERROR_RESPONSE_NEEDLES = (
    "trajectory not found",
)


@dataclass(slots=True)
class PendingInterruptContext:
    created_at: float
    keyword: str
    interrupted_state: str
    playback_snapshot: PlaybackProgressSnapshot | None


@dataclass(frozen=True, slots=True)
class VoiceTurnTiming:
    speech_ended_at: float | None
    endpoint_committed_at: float
    endpoint_reason: str

class _OutputInterruptSignal:
    """A playback cancellation gate independent of backend-turn cancellation."""
    def __init__(self, assistant, parent, *, request_generation=None):
        self.assistant, self.parent = assistant, parent
        self.epoch = getattr(assistant, '_output_mute_epoch', 0)
        generation = (
            _REQUEST_CONTEXT_GENERATION.get()
            if request_generation is None
            else request_generation
        )
        ctx = getattr(assistant, 'state_context', None)
        self._track_generation = None
        self._stale_on_init = False
        if generation is not None and isinstance(ctx, dict):
            if ctx.get('current_request_generation') == generation:
                self._track_generation = generation
            else:
                checker = getattr(assistant, '_is_current_request_context', None)
                if callable(checker) and not checker():
                    self._stale_on_init = True

    def is_set(self):
        if self._stale_on_init:
            return True
        if self._track_generation is not None:
            ctx = getattr(self.assistant, 'state_context', None)
            if isinstance(ctx, dict) and ctx.get('current_request_generation') != self._track_generation:
                return True
        return bool((self.parent and self.parent.is_set()) or
            getattr(self.assistant, 'output_muted', False) or
            self.epoch != getattr(self.assistant, '_output_mute_epoch', 0))

    async def wait(self):
        while not self.is_set():
            await asyncio.sleep(.025)
        return True


class _TurnProgress:
    def __init__(self, assistant, *, speak: bool):
        self.assistant = assistant
        self.key = _REQUEST_CONTEXT_TURN_ID.get() or object()
        self.speak = speak
        self.visible = False
        self.cancel_audio = threading.Event()
        self.queue = asyncio.Queue()
        self.worker = None

    def update(self, event: AgentProgress):
        assistant = self.assistant
        if (
            not event.text.strip()
            or not assistant._is_current_request_context()
            or (assistant.interrupt_signal and assistant.interrupt_signal.is_set())
        ):
            return
        prefix = "嗯... "
        text = event.text if event.text.startswith(prefix) else prefix + event.text
        self.visible = True
        assistant.on_agent_progress(self.key, replace(event, text=text))
        if self.speak and event.completed and not self.cancel_audio.is_set() and not assistant.output_muted:
            self.queue.put_nowait((text, _OutputInterruptSignal(assistant, self.cancel_audio)))
            if self.worker is None:
                self.worker = asyncio.create_task(self._speak())

    async def _speak(self):
        assistant = self.assistant
        generation = _REQUEST_CONTEXT_GENERATION.get()
        turn_id = _REQUEST_CONTEXT_TURN_ID.get()
        engine = assistant.tts_engine
        synthesize = getattr(engine, "synthesize_stream", None)
        if getattr(type(engine), "synthesize_progress", None) is not None:
            synthesize = engine.synthesize_progress
        if not callable(synthesize):
            return
        while not self.cancel_audio.is_set():
            text, signal = await self.queue.get()
            if signal.is_set() or not assistant._is_current_request_context():
                continue
            try:
                chunks = synthesize(text, signal, response_generation=generation, turn_id=turn_id)
                try:
                    async for chunk in chunks:
                        if signal.is_set() or not assistant._is_current_request_context():
                            break
                        # Progress audio must not become the interrupted answer's transcript.
                        chunk = replace(chunk, metadata=None, cancel_signal=signal)
                        await asyncio.to_thread(assistant.audio_player.play, chunk)
                finally:
                    await chunks.aclose()
            except Exception:
                logger.exception("Failed to play agent progress.")

    def stop_audio(self):
        if not self.cancel_audio.is_set():
            self.cancel_audio.set()
            if self.worker is not None:
                self.worker.cancel()

    async def close(self, *, interrupted: bool):
        self.stop_audio()
        if self.visible:
            self.assistant.on_agent_progress(self.key, None, interrupted=interrupted)
        if self.worker is not None:
            try:
                await self.worker
            except asyncio.CancelledError:
                pass


class VoiceAssistant:
    def __init__(self):
        self.app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.voice_input_enabled = config.get('interaction', 'voice_input', default=True)
        self.voice_input_unavailable_reason: str | None = None
        self.voice_output_enabled = config.get('interaction', 'voice_output', default=True)
        self.output_muted = not self.voice_output_enabled
        self._output_mute_epoch = 0
        self.pipeline_composition = PipelineCompositionRoot.build(config)
        self.runtime_selection = self.pipeline_composition.selection
        self.pipeline_runtime = self.pipeline_composition.coordinator
        self.backend_catalog = self.pipeline_composition.backend_catalog
        self.backend_selection = self.pipeline_composition.backend_selection
        self.sm = VoiceAssistantStateMachine(hot_listen_timeout=self._effective_hot_listen_timeout())
        self.state_callback = None
        self.message_callback = None
        self.session_refresh_callback = None
        self.schedule_change_callback = None

        from utils.audio_devices import resolve_audio_device
        self.capture = AudioCapture(
            device=resolve_audio_device(config.get('audio', 'input_device', default={}) or None, 'input') if self.voice_input_enabled else None,
            sample_rate=config.get("audio", "input_sample_rate"),
            channels=1,
            blocksize=config.get("audio", "input_block_size")
        )
        self.audio_player = AudioPlayer(
            device=resolve_audio_device(config.get('audio', 'output_device', default={}) or None, 'output') if self.voice_output_enabled else None,
            sample_rate=config.get("audio", "output_sample_rate"),
            channels=1,
            blocksize=config.get("audio", "output_block_size"),
            max_queue_chunks=self.runtime_selection.settings.playback_queue_chunks,
        )

        self.vad = None
        if self.voice_input_enabled:
            try:
                self.vad = self._create_voice_activity_detector()
            except (ImportError, OSError, RuntimeError) as exc:
                if not is_windows_app_control_block(exc):
                    raise
                self._disable_blocked_voice_input(exc)

        whisper_backend = self.backend_selection.stt
        groq_whisper_config = config.get("whisper", "groq", default={}) or {}
        groq_confidence_gate_config = groq_whisper_config.get("confidence_gate", {}) or {}

        # Large local Whisper models can take a long time to load; keep GUI startup responsive.
        from core.local_asr import local_profile_kwargs
        self.transcriber = BackgroundTranscriber(
            backend=whisper_backend,
            gemini_api_key=config.get("gemini", "api_key", default=""),
            gemini_api_key_env=config.get("gemini", "api_key_env", default="GEMINI_API_KEY"),
            gemini_settings=config.get("whisper", "gemini", default={}),
            input_sample_rate=config.get("audio", "input_sample_rate", default=16000),
            **local_profile_kwargs(config),
            model_size=config.get("whisper", "model_size"),
            device=config.get("whisper", "device"),
            compute_type=config.get("whisper", "compute_type", default="int8"),
            language=config.get("whisper", "language", default="zh"),
            initial_prompt=config.get("whisper", "initial_prompt", default="以下是繁體中文語音內容的逐字稿。"),
            groq_api_key=groq_whisper_config.get("api_key"),
            groq_api_key_env=groq_whisper_config.get("api_key_env", "GROQ_API_KEY"),
            groq_model=groq_whisper_config.get("model", "whisper-large-v3"),
            groq_api_url=groq_whisper_config.get(
                "api_url",
                "https://api.groq.com/openai/v1/audio/transcriptions",
            ),
            groq_timeout_seconds=groq_whisper_config.get("timeout_seconds", 30.0),
            groq_confidence_gate_enabled=groq_confidence_gate_config.get("enabled", True),
            groq_confidence_gate_avg_logprob_threshold=groq_confidence_gate_config.get(
                "avg_logprob_threshold",
                -1.0,
            ),
            groq_confidence_gate_no_speech_prob_threshold=groq_confidence_gate_config.get(
                "no_speech_prob_threshold",
                0.9,
            ),
            groq_confidence_gate_temperature_threshold=groq_confidence_gate_config.get(
                "temperature_threshold",
                0.0,
            ),
            groq_confidence_gate_min_transcript_similarity=groq_confidence_gate_config.get(
                "min_transcript_similarity",
                0.5,
            ),
        ) if self.voice_input_enabled else None

        wake_word_keywords_file = self._resolve_app_path(
            config.get("wake_word", "keywords_file", default="keywords.txt"),
            "keywords.txt",
        )
        wake_word_model_dir = self._resolve_app_path(
            config.get(
                "wake_word",
                "model_dir",
                default="models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01",
            ),
            "models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01",
        )
        self.wake_word = WakeWordDetector(
            keywords_file=wake_word_keywords_file,
            model_dir=wake_word_model_dir
        ) if self.voice_input_enabled else None

        self.sentence_builder = SentenceBuilder()

        self.llm_client = self._create_current_llm_client()
        gemini_tts = self.backend_selection.tts == "gemini"
        if self.runtime_selection.settings.adaptive_chunking or gemini_tts:
            self.chunker = AdaptiveChunkPolicy(
                split_punctuation=(
                    str(config.get("semantic_chunker", "split_punctuation") or "")
                    + str(config.get("semantic_chunker", "also_split") or "")
                ),
                min_first_chars=config.get("tts", "gemini", "first_chunk_min_chars", default=200) if gemini_tts else config.get(
                    "pipeline_v2_5", "tts_first_chunk_min_chars", default=12
                ),
                min_chars=config.get("tts", "gemini", "chunk_min_chars", default=800) if gemini_tts else config.get(
                    "pipeline_v2_5", "tts_chunk_min_chars", default=20
                ),
                max_chars=config.get("tts", "gemini", "chunk_max_chars", default=1800) if gemini_tts else config.get(
                    "pipeline_v2_5", "tts_chunk_max_chars", default=80
                ),
            )
        else:
            self.chunker = SemanticChunker(
                split_punctuation=config.get("semantic_chunker", "split_punctuation"),
                also_split=config.get("semantic_chunker", "also_split")
            )
        self.llm_output_processor = LLMOutputProcessor()

        self.tts_engine = create_tts_engine(
            config,
            app_dir=self.app_dir,
            sample_rate=config.get("audio", "output_sample_rate"),
        )
        self.whisper_audio_archive = self._create_whisper_audio_archive()
        self.speaker_recognizer = self._create_speaker_recognizer() if self.voice_input_enabled else None
        self.presence_tracker = PresenceTracker(
            presence_ttl_seconds=self._resolve_presence_ttl_seconds(),
            enabled=self._presence_enabled(),
        )
        self.schedule_manager = self._create_schedule_manager()
        self.whiteboard_manager = self._create_whiteboard_manager()
        self.heartbeat = HeartbeatScheduler(
            interval_seconds=self._resolve_heartbeat_interval_seconds(),
            fire_callback=self._on_heartbeat_fire,
        )
        self.schedule_poller = SchedulePoller(
            interval_seconds=self._resolve_schedule_poll_interval_seconds(),
            fire_callback=self._on_schedule_poll,
        )

        self.async_loop = None
        self.async_thread = None
        self._async_loop_ready_event = None
        self.perception_thread = None
        self.interrupt_signal = None
        self.state_context = {
            "current_llm_future": None,
            "current_llm_client": None,
            "current_request_generation": None,
        }
        self._request_generation = 0
        self.last_backend_switch_error = ""
        self._backend_switch_in_progress = False
        self._backend_switch_candidate = None
        self._shutdown_started = False
        self._active_request_started_at = 0.0
        self._active_request_first_token_received = False
        now = time.monotonic()
        self.last_interaction_time = now
        self.last_session_activity_time = now
        self._collecting_started_at = 0.0
        self._speech_started_at = 0.0
        self.is_vad_speaking = False
        self._audio_pipeline_generation = 0
        self._pending_endpoint_audio = None
        self._pending_endpoint_deadline = 0.0
        self._pending_endpoint_generation = None
        self._pending_endpoint_speech_ended_at = None
        self._continued_utterance_audio = None
        self._fallback_silence_started_at = 0.0
        self.component_lock = threading.Lock()
        self.request_lock = threading.Lock()
        self.callback_lock = threading.Lock()
        self.resource_cleanup_lock = threading.Lock()
        self._closed_llm_clients = []
        self._tts_engine_closed = False
        self.session_refresh_lock = threading.Lock()
        self._session_refresh_in_progress = False
        self.voice_execution_lock = threading.Lock()
        self.voice_execution_generation = 0
        self.activity_prompt_lock = threading.Lock()
        self.pending_interrupt_context_lock = threading.Lock()
        self._llm_failure_timestamps = deque()
        self._llm_circuit_open_until = 0.0
        self._llm_circuit_last_reason = None
        self.running = False
        self.voice_paused = not self.voice_input_enabled
        self.user_activity_prompt_active = False
        self.user_activity_interrupt_signal = None
        self.pending_interrupt_context = None
        self._heartbeat_active = False
        self._heartbeat_cancel_event = None
        self._heartbeat_cancel_reason = None
        self._last_heartbeat_speak_time = 0.0
        self._heartbeat_consecutive_nop_count = 0
        self._ignore_audio_until = 0.0
        self._heartbeat_off_hours_logged = False
        self._pending_report_delivery_by_request = {}
        self._pending_cancel_trace_id = None
        self._cancel_metrics_lock = threading.Lock()
        self._active_request_task = None
        self._active_request_generation = None
        self._speaker_task_lock = threading.Lock()
        self._speaker_active_future: Future | None = None
        self._speaker_tasks_closed = False

    def _resolve_app_path(self, configured_path: str | None, fallback_dir_name: str) -> str:
        raw_path = configured_path or fallback_dir_name
        if os.path.isabs(raw_path):
            return raw_path
        return os.path.join(self.app_dir, raw_path)

    def _create_voice_activity_detector(self):
        from core.vad import VoiceActivityDetector

        return VoiceActivityDetector(
            threshold=config.get("vad", "threshold"),
            sampling_rate=config.get("audio", "input_sample_rate"),
            min_silence_duration_ms=config.get("vad", "min_silence_duration_ms"),
            speech_pad_ms=config.get("vad", "speech_pad_ms", default=30),
        )

    def _disable_blocked_voice_input(self, error: Exception):
        self.voice_input_enabled = False
        self.voice_paused = True
        self.voice_input_unavailable_reason = "Windows 應用程式控制原則封鎖了語音辨識元件。"
        logger.warning("Continuing with text input after Windows blocked voice input (%s).", type(error).__name__)

    def _drain_capture_queue(self) -> int:
        """Drop already-captured microphone chunks that belong to a previous state."""
        try:
            audio_q = self.capture.get_audio_queue()
        except Exception:
            return 0

        try:
            pending = audio_q.qsize()
        except Exception:
            pending = 0
        if not isinstance(pending, int) or pending <= 0:
            return 0

        drained = 0
        for _ in range(min(pending, 1000)):
            try:
                audio_q.get_nowait()
                drained += 1
            except queue.Empty:
                break
            except Exception:
                break
        return drained

    def _audio_input_guard_active(self) -> bool:
        return time.monotonic() < self._ignore_audio_until

    def _begin_hot_listen_audio_guard(self, *, reason: str):
        self._ignore_audio_until = max(
            self._ignore_audio_until,
            time.monotonic() + _HOT_LISTEN_AUDIO_GUARD_SECONDS,
        )
        drained_chunks = self._drain_capture_queue()
        log_event(
            logger,
            logging.DEBUG,
            "audio_input.guard_started",
            reason=reason,
            duration_seconds=f"{_HOT_LISTEN_AUDIO_GUARD_SECONDS:.3f}",
            drained_chunks=drained_chunks,
        )

    @staticmethod
    def _combine_audio_parts(*parts):
        valid_parts = [part for part in parts if part is not None and len(part) > 0]
        if not valid_parts:
            return None
        if len(valid_parts) == 1:
            return valid_parts[0]
        return np.concatenate(valid_parts)

    def _clear_pending_endpoint_locked(self) -> None:
        self._pending_endpoint_audio = None
        self._pending_endpoint_deadline = 0.0
        self._pending_endpoint_generation = None
        self._pending_endpoint_speech_ended_at = None
        self._continued_utterance_audio = None
        self._fallback_silence_started_at = 0.0

    def _reset_audio_pipeline_locked(self, *, clear_pre_roll: bool = True, reset_vad: bool = True) -> None:
        """Reset audio decoders and invalidate events produced before this reset."""
        self._audio_pipeline_generation += 1
        self.pipeline_runtime.advance_audio_capture_epoch()
        self.is_vad_speaking = False
        self.sentence_builder.reset(clear_pre_roll=clear_pre_roll)
        if reset_vad and self.vad is not None:
            self.vad.reset_states()
        reset_wake_word_stream = getattr(self.wake_word, "reset_stream", None)
        if callable(reset_wake_word_stream):
            reset_wake_word_stream()
        self._clear_pending_endpoint_locked()

    def _idle_listen_max_buffer_samples(self) -> int:
        raw_rate = config.get("audio", "input_sample_rate", default=16000)
        try:
            sample_rate = int(raw_rate)
        except (TypeError, ValueError):
            sample_rate = 16000
        if sample_rate <= 0:
            sample_rate = 16000
        return int(sample_rate * _IDLE_LISTEN_MAX_BUFFER_SECONDS)

    def _consume_sentence_chunk(
        self,
        chunk,
        speech_event,
        event_generation: int,
        *,
        max_buffer_samples: int | None = None,
    ):
        """Apply a VAD event only if no pipeline reset happened after it was produced."""
        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                log_event(
                    logger,
                    logging.DEBUG,
                    "vad.event_discarded",
                    reason="stale_generation",
                    event_generation=event_generation,
                    current_generation=self._audio_pipeline_generation,
                )
                return False, None
            if max_buffer_samples is None:
                return True, self.sentence_builder.add_chunk(chunk, speech_event)
            return True, self.sentence_builder.add_chunk(
                chunk, speech_event, max_buffer_samples=max_buffer_samples
            )

    def _audio_generation_is_current(self, event_generation: int) -> bool:
        with self.component_lock:
            return event_generation == self._audio_pipeline_generation

    def _effective_no_speech_timeout(self) -> float:
        raw_timeout = config.get(
            "vad",
            "no_speech_timeout_seconds",
            default=_NO_SPEECH_TIMEOUT_FALLBACK_SECONDS,
        )
        try:
            timeout = float(raw_timeout)
        except (TypeError, ValueError):
            timeout = _NO_SPEECH_TIMEOUT_FALLBACK_SECONDS
        if timeout <= 0:
            timeout = _NO_SPEECH_TIMEOUT_FALLBACK_SECONDS
        return timeout

    def _effective_endpoint_grace_seconds(self) -> float:
        raw_grace_ms = config.get(
            "vad",
            "endpoint_grace_ms",
            default=_ENDPOINT_GRACE_FALLBACK_MS,
        )
        try:
            grace_ms = float(raw_grace_ms)
        except (TypeError, ValueError):
            grace_ms = _ENDPOINT_GRACE_FALLBACK_MS
        grace_ms = min(max(grace_ms, 0.0), _ENDPOINT_GRACE_MAX_MS)
        return grace_ms / 1000.0

    def _effective_fallback_silence_seconds(self) -> float:
        raw_duration_ms = config.get(
            "vad",
            "fallback_silence_duration_ms",
            default=_FALLBACK_SILENCE_DURATION_MS,
        )
        try:
            duration_ms = float(raw_duration_ms)
        except (TypeError, ValueError):
            duration_ms = _FALLBACK_SILENCE_DURATION_MS
        if duration_ms <= 0:
            duration_ms = _FALLBACK_SILENCE_DURATION_MS
        return duration_ms / 1000.0

    def _effective_fallback_silence_rms_threshold(self) -> float:
        raw_threshold = config.get(
            "vad",
            "fallback_silence_rms_threshold",
            default=_FALLBACK_SILENCE_RMS_THRESHOLD,
        )
        try:
            threshold = float(raw_threshold)
        except (TypeError, ValueError):
            threshold = _FALLBACK_SILENCE_RMS_THRESHOLD
        return min(max(threshold, 0.0), 1.0)

    def _mark_speech_started(self, event_generation: int) -> None:
        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                return
            if self.sm.current_state == State.COLLECTING and not self._speech_started_at:
                self._speech_started_at = time.monotonic()

    def _resume_pending_endpoint(self, event_generation: int) -> bool:
        """Merge a quick speech restart back into the utterance pending submission."""
        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                return False
            if self._pending_endpoint_audio is None:
                return False
            self._continued_utterance_audio = self._combine_audio_parts(
                self._continued_utterance_audio,
                self._pending_endpoint_audio,
            )
            self._pending_endpoint_audio = None
            self._pending_endpoint_deadline = 0.0
            self._pending_endpoint_generation = None
            self._pending_endpoint_speech_ended_at = None
            self._fallback_silence_started_at = 0.0
        log_event(logger, logging.INFO, "collecting.endpoint_resumed")
        return True

    def _queue_pending_endpoint(self, result_audio, event_generation: int) -> bool:
        grace_seconds = self._effective_endpoint_grace_seconds()
        speech_ended_at = time.monotonic()
        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                return False
            pending_audio = self._combine_audio_parts(
                self._continued_utterance_audio,
                result_audio,
            )
            self._continued_utterance_audio = None
            if pending_audio is None:
                return False
            self._pending_endpoint_audio = pending_audio
            self._pending_endpoint_deadline = speech_ended_at + grace_seconds
            self._pending_endpoint_generation = self._audio_pipeline_generation
            self._pending_endpoint_speech_ended_at = speech_ended_at
        log_event(
            logger,
            logging.DEBUG,
            "collecting.endpoint_pending",
            grace_seconds=f"{grace_seconds:.3f}",
            samples=len(pending_audio),
        )
        return True

    def _handle_pending_endpoint(self) -> bool:
        if self.sm.current_state != State.COLLECTING:
            return False
        now = time.monotonic()
        with self.component_lock:
            if self._pending_endpoint_audio is None:
                return False
            if self._pending_endpoint_generation != self._audio_pipeline_generation:
                self._clear_pending_endpoint_locked()
                return False
            if now < self._pending_endpoint_deadline:
                return False
            result_audio = self._pending_endpoint_audio
            speech_ended_at = self._pending_endpoint_speech_ended_at
            self._reset_audio_pipeline_locked(clear_pre_roll=True)

        self._collecting_started_at = 0.0
        self._speech_started_at = 0.0
        log_event(
            logger,
            logging.INFO,
            "collecting.endpoint_committed",
            samples=len(result_audio),
        )
        self._update_state(State.SENDING)
        self._start_execution_thread(
            result_audio,
            timing=VoiceTurnTiming(
                speech_ended_at=speech_ended_at,
                endpoint_committed_at=now,
                endpoint_reason="vad_grace",
            ),
        )
        return True

    def _handle_fallback_silence(self, chunk, event_generation: int) -> bool:
        """Force-finish a stuck VAD utterance after sustained low-energy input."""
        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                return False
            if not self.is_vad_speaking or not self.sentence_builder.has_partial_audio():
                self._fallback_silence_started_at = 0.0
                return False

        chunk_float = np.asarray(chunk, dtype=np.float32).reshape(-1) / 32768.0
        if chunk_float.size == 0:
            return False
        rms = float(np.sqrt(np.mean(chunk_float * chunk_float)))
        threshold = self._effective_fallback_silence_rms_threshold()
        now = time.monotonic()

        with self.component_lock:
            if event_generation != self._audio_pipeline_generation:
                return False
            if not self.is_vad_speaking:
                self._fallback_silence_started_at = 0.0
                return False
            if rms > threshold:
                self._fallback_silence_started_at = 0.0
                return False
            if not self._fallback_silence_started_at:
                self._fallback_silence_started_at = now
                return False
            quiet_seconds = now - self._fallback_silence_started_at
            required_seconds = self._effective_fallback_silence_seconds()
            if quiet_seconds < required_seconds:
                return False

            speech_ended_at = self._fallback_silence_started_at
            result_audio = self._combine_audio_parts(
                self._continued_utterance_audio,
                self.sentence_builder.flush_partial(),
            )
            self._reset_audio_pipeline_locked(clear_pre_roll=True)

        if result_audio is None:
            return False
        self._collecting_started_at = 0.0
        self._speech_started_at = 0.0
        log_event(
            logger,
            logging.WARNING,
            "collecting.fallback_silence_committed",
            quiet_seconds=f"{quiet_seconds:.3f}",
            rms=f"{rms:.6f}",
            threshold=f"{threshold:.6f}",
            samples=len(result_audio),
        )
        self._update_state(State.SENDING)
        self._start_execution_thread(
            result_audio,
            timing=VoiceTurnTiming(
                speech_ended_at=speech_ended_at,
                endpoint_committed_at=now,
                endpoint_reason="fallback_silence",
            ),
        )
        return True

    def _should_send_timeout_partial(self, partial_audio, command_timeout_seconds: float) -> bool:
        if partial_audio is None or len(partial_audio) == 0:
            return False

        sample_rate = config.get("audio", "input_sample_rate", default=16000) or 16000
        duration_seconds = len(partial_audio) / float(sample_rate)
        if duration_seconds < _TIMEOUT_PARTIAL_MIN_SECONDS:
            log_event(
                logger,
                logging.INFO,
                "collecting.timeout_partial_rejected",
                duration_seconds=f"{duration_seconds:.3f}",
                minimum_seconds=f"{_TIMEOUT_PARTIAL_MIN_SECONDS:.3f}",
                samples=len(partial_audio),
            )
            return False
        log_event(
            logger,
            logging.INFO,
            "collecting.timeout_partial_accepted",
            duration_seconds=f"{duration_seconds:.3f}",
            timeout_seconds=f"{float(command_timeout_seconds):.3f}",
            samples=len(partial_audio),
        )
        return True

    def _handle_collecting_timeout(self) -> bool:
        if self.sm.current_state != State.COLLECTING or not self._collecting_started_at:
            return False
        now = time.monotonic()
        speech_started = bool(self._speech_started_at)
        if speech_started:
            raw_timeout = config.get("vad", "command_timeout_seconds", default=60.0)
            try:
                timeout_seconds = float(raw_timeout)
            except (TypeError, ValueError):
                timeout_seconds = 60.0
            if timeout_seconds <= 0:
                timeout_seconds = 60.0
            elapsed = now - self._speech_started_at
            reason = "max_utterance"
        else:
            timeout_seconds = self._effective_no_speech_timeout()
            elapsed = now - self._collecting_started_at
            reason = "no_speech"

        if elapsed <= timeout_seconds:
            return False

        with self.component_lock:
            partial_audio = None
            if speech_started:
                partial_audio = self._combine_audio_parts(
                    self._continued_utterance_audio,
                    self._pending_endpoint_audio,
                    self.sentence_builder.flush_partial(),
                )
            self._reset_audio_pipeline_locked(clear_pre_roll=True)
        log_event(
            logger,
            logging.WARNING,
            "collecting.timeout",
            reason=reason,
            elapsed_seconds=elapsed,
            timeout_seconds=timeout_seconds,
            flushed_partial_audio=bool(partial_audio is not None and len(partial_audio) > 0),
            partial_samples=(len(partial_audio) if partial_audio is not None else 0),
        )
        self._collecting_started_at = 0.0
        self._speech_started_at = 0.0
        if speech_started and self._should_send_timeout_partial(partial_audio, timeout_seconds):
            self._update_state(State.SENDING)
            self._start_execution_thread(
                partial_audio,
                timing=VoiceTurnTiming(
                    speech_ended_at=None,
                    endpoint_committed_at=now,
                    endpoint_reason="max_utterance_timeout",
                ),
            )
        else:
            self._update_state(State.IDLE_LISTEN)
        return True

    def _create_whisper_audio_archive(self):
        if not self._bool_config_value(
            config.get("whisper_audio_archive", "enabled", default=True),
            default=True,
        ):
            logger.info("Whisper audio archiving disabled by config.")
            return None

        sidecar_enabled = config.get(
            "whisper_audio_archive",
            "write_transcript_sidecar",
            default=True,
        )
        archive_dir = self._resolve_app_path(
            config.get("whisper_audio_archive", "directory", default="whisper_audio_archive"),
            "whisper_audio_archive",
        )
        try:
            archive = WhisperAudioArchive(
                base_dir=archive_dir,
                sample_rate=config.get("audio", "input_sample_rate"),
                write_transcript_sidecar=self._bool_config_value(
                    sidecar_enabled,
                    default=True,
                ),
            )
            log_event(
                logger,
                logging.INFO,
                "whisper_archive.enabled",
                directory=archive_dir,
                sidecar=self._bool_config_value(sidecar_enabled, default=True),
            )
            return archive
        except Exception as e:
            logger.warning(f"Failed to initialize Whisper audio archive: {e}")
            return None

    def _create_speaker_recognizer(self):
        if not self._bool_config_value(
            config.get("speaker_recognition", "enabled", default=True),
            default=True,
        ):
            logger.info("Speaker recognition disabled by config.")
            return None

        profile_dir = self._resolve_app_path(
            config.get("speaker_recognition", "profile_dir", default="voice_profiles"),
            "voice_profiles",
        )
        threshold = config.get("speaker_recognition", "threshold", default=0.75)
        min_duration_seconds = config.get(
            "speaker_recognition",
            "min_duration_seconds",
            default=0.8,
        )
        min_score_margin = config.get(
            "speaker_recognition",
            "min_score_margin",
            default=0.0,
        )
        try:
            from core.speaker_recognizer import SpeakerRecognizer

            recognizer = SpeakerRecognizer(
                profile_dir=profile_dir,
                threshold=threshold,
                sample_rate=config.get("audio", "input_sample_rate"),
                min_duration_seconds=min_duration_seconds,
                min_score_margin=min_score_margin,
            )
        except Exception as e:
            logger.warning(f"Failed to initialize speaker recognizer: {e}")
            return None

        if not recognizer.is_available():
            logger.warning(
                "Speaker recognizer backend unavailable. Continuing without speaker ID."
            )
            return None

        profile_embeddings = getattr(recognizer, "profile_embeddings", {})
        if isinstance(profile_embeddings, dict):
            active_profiles = sorted(profile_embeddings.keys())
        else:
            active_profiles = []

        log_event(
            logger,
            logging.INFO,
            "speaker_recognition.enabled",
            profile_dir=profile_dir,
            backend=getattr(recognizer, "backend_name", "unknown"),
            threshold=f"{float(threshold):.2f}",
            min_duration_seconds=f"{float(min_duration_seconds):.2f}",
            min_score_margin=f"{float(min_score_margin):.2f}",
            profile_count=len(active_profiles),
            active_profiles=active_profiles,
        )

        return recognizer

    @staticmethod
    def _format_system_hint(message: str | None) -> str:
        if not message:
            return ""
        compact = " ".join(str(message).split())
        if not compact:
            return ""
        return f"(系統提示: {compact})"

    @staticmethod
    def _extract_transcript_for_llm(text: str) -> tuple[str | None, str | None]:
        if text == NOISY_TRANSCRIPT_PLACEHOLDER:
            return NOISY_TRANSCRIPT_SYSTEM_HINT, None
        return None, text

    def _build_llm_text(
        self,
        text: str,
        speaker_name: str | None,
        interrupt_notice: str | None = None,
        request_id: str | None = None,
        extra_system_hint: str | None = None,
    ) -> str:
        sections: list[str] = []
        if interrupt_notice:
            sections.append(self._format_system_hint(interrupt_notice))

        transcript_hint, transcript_text = self._extract_transcript_for_llm(text)
        if transcript_hint:
            sections.append(self._format_system_hint(transcript_hint))

        if speaker_name:
            sections.append(
                self._format_system_hint(f"這句話的說話者可能是 {speaker_name}。")
            )

        if speaker_name:
            report_context = self._pending_report_context_for_speaker(
                speaker_name,
                text,
                request_id=request_id,
            )
            if report_context:
                sections.append(self._format_system_hint(report_context))

        if extra_system_hint:
            sections.append(self._format_system_hint(extra_system_hint))

        if transcript_text:
            sections.append(transcript_text)

        return "\n".join(section for section in sections if section)

    @staticmethod
    def _normalize_report_intent_text(text: str | None) -> str:
        return " ".join(str(text or "").strip().lower().split())

    @classmethod
    def _is_affirmative_report_reply(cls, text: str | None) -> bool:
        normalized = cls._normalize_report_intent_text(text)
        if not normalized:
            return False
        affirmative_values = {
            "好",
            "好的",
            "可以",
            "要",
            "要聽",
            "請說",
            "說吧",
            "念給我聽",
            "給我聽",
            "yes",
            "y",
            "ok",
            "okay",
        }
        return normalized in affirmative_values or normalized.startswith(("好，", "好,", "可以，", "可以,"))

    @classmethod
    def _is_decline_report_reply(cls, text: str | None) -> bool:
        normalized = cls._normalize_report_intent_text(text)
        if not normalized:
            return False
        decline_values = {
            "不用",
            "不用了",
            "不要",
            "不要了",
            "先不用",
            "先不要",
            "晚點",
            "等一下",
            "no",
            "not now",
        }
        return normalized in decline_values

    @classmethod
    def _is_explicit_report_request(cls, text: str | None) -> bool:
        normalized = cls._normalize_report_intent_text(text)
        if not normalized:
            return False
        has_report_word = any(word in normalized for word in ("報告", "回報", "report"))
        has_delivery_word = any(
            word in normalized
            for word in (
                "聽",
                "看",
                "說",
                "念",
                "查看",
                "內容",
                "領取",
                "給我",
                "tell",
                "show",
                "read",
            )
        )
        return has_report_word and has_delivery_word

    def _pending_report_context_for_speaker(
        self,
        speaker_name: str | None,
        user_text: str | None,
        *,
        request_id: str | None = None,
    ) -> str | None:
        if not self._schedule_enabled() or not speaker_name:
            return None
        try:
            if self._is_decline_report_reply(user_text):
                result = self.schedule_manager.decline_pending_report_prompt(
                    speaker_name,
                    request_id=request_id,
                )
                if int(result.get("declined_count") or 0) > 0:
                    return "使用者已表示現在不要聽排程報告。請簡短確認，且不要透露報告內容。"

            awaiting_sensitive = self.schedule_manager.has_awaiting_sensitive_confirmation(speaker_name)
            awaiting_offer = self.schedule_manager.has_awaiting_report_offer(speaker_name)
            wants_report = self._is_explicit_report_request(user_text)
            confirms_report = self._is_affirmative_report_reply(user_text)

            if wants_report or (awaiting_sensitive and confirms_report) or (awaiting_offer and confirms_report):
                result = self.schedule_manager.prepare_report_delivery_for_recipient(
                    speaker_name,
                    request_id=request_id,
                    sensitive_confirmed=bool(awaiting_sensitive and confirms_report),
                )
                status = result.get("status")
                if status == "needs_confirmation":
                    return (
                        "使用者要求領取一份敏感排程報告。請只確認是否現在要聽內容，"
                        "不要透露報告本文；確認後下一輪才可交付。"
                    )
                reports = result.get("reports") or []
                if reports:
                    report = reports[0]
                    body = report.get("body") or ""
                    title = report.get("title") or "排程報告"
                    if request_id:
                        self._pending_report_delivery_by_request[request_id] = {
                            "reports": [
                                {
                                    "report_id": report.get("report_id"),
                                    "body": body,
                                }
                            ],
                            "report_ids": [report.get("report_id")],
                            "delivered_by": speaker_name,
                        }
                    return (
                        f"使用者已明確要求領取給 {speaker_name} 的排程報告。"
                        f"請自然交付這份報告內容，並只根據以下內容回覆。報告標題：{title}。"
                        f"報告內容：{body}"
                    )
                return result.get("message_for_user")

            return self.schedule_manager.pending_report_notice_for_recipient(
                speaker_name,
                limit=self._resolve_pending_report_availability_limit(),
                request_id=request_id,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "schedule.pending_report_notice_failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return None

    @staticmethod
    def _response_contains_report_body(response_text: str | None, body: str | None) -> bool:
        response = " ".join(str(response_text or "").split())
        report_body = " ".join(str(body or "").split())
        if not response or not report_body:
            return False
        if report_body in response:
            return True
        fragments = [
            fragment.strip()
            for fragment in report_body.replace("！", "。").replace("？", "。").replace("!", ".").replace("?", ".").split("。")
            if len(fragment.strip()) >= 8
        ]
        return any(fragment in response for fragment in fragments)

    def _mark_delivered_reports_for_request(
        self,
        request_id: str | None,
        *,
        delivered_by: str | None = None,
        response_text: str | None = None,
    ) -> None:
        if not request_id:
            return
        pending = self._pending_report_delivery_by_request.pop(request_id, None)
        if not pending:
            return
        report_items = pending.get("reports") or [
            {"report_id": report_id, "body": None}
            for report_id in (pending.get("report_ids") or [])
        ]
        delivered_any = False
        for report_item in report_items:
            report_id = report_item.get("report_id")
            if not report_id:
                continue
            if not self._response_contains_report_body(response_text, report_item.get("body")):
                log_event(
                    logger,
                    logging.INFO,
                    "schedule.report_delivery_not_marked",
                    request_id=request_id,
                    report_id=report_id,
                    reason="body_not_in_response",
                )
                continue
            try:
                delivered_by_value = delivered_by or pending.get("delivered_by")
                mark_result = self.schedule_manager.mark_report_delivered(
                    report_id,
                    delivered_by=delivered_by_value,
                    request_id=request_id,
                )
                if mark_result.get("status") == TOOL_STATUS_UPDATED:
                    delivered_any = True
                    log_event(
                        logger,
                        logging.INFO,
                        "schedule.report_delivery_marked",
                        request_id=request_id,
                        report_id=report_id,
                        delivered_by=delivered_by_value,
                    )
                else:
                    log_event(
                        logger,
                        logging.WARNING,
                        "schedule.report_delivery_mark_failed",
                        request_id=request_id,
                        report_id=report_id,
                        status=mark_result.get("status"),
                        errors=mark_result.get("errors"),
                    )
            except Exception as exc:
                log_event(
                    logger,
                    logging.WARNING,
                    "schedule.report_delivery_mark_failed",
                    request_id=request_id,
                    report_id=report_id,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
        if delivered_any:
            self.on_schedule_changed()

    def _clear_report_delivery_for_request(self, request_id: str | None) -> None:
        if request_id:
            self._pending_report_delivery_by_request.pop(request_id, None)

    def _build_llm_prompt(self, text: str, *, current_time: str) -> str:
        voice_input = getattr(self, "voice_input_enabled", True)
        voice_output = getattr(self, "voice_output_enabled", True)
        output_muted = getattr(self, "output_muted", not voice_output)
        output_hint = (
            "語音輸出已開啟，打字的回覆也可能朗讀"
            if voice_output and not output_muted
            else "目前只顯示文字，不朗讀"
        )
        sections = [
            self._format_system_hint(f"目前時間：{current_time}"),
            self._format_system_hint(
                "新 session 或規則尚未載入時，先讀工作目錄的 AGENTS.md 與 MEMORY.md；"
                "操作工具前讀 TOOLS.md。已載入且未變更時不必重讀。"
            ),
            self._format_system_hint(
                "正式 UI 左側是 Sophia 角色／白板，右側是純文字對話、多行輸入與收音／播音圖示。"
                "本次 backend、model、輸入與輸出方式固定，沒有設定抽屜或模式切換；"
                "要改設定需 Alt+F4 關閉後重新啟動。"
                f"輸入設定是{'語音加文字' if voice_input else '固定文字'}；{output_hint}。"
                "對話氣泡不渲染 Markdown，最終回覆用自然句子，表格、程式碼與格式化內容放白板。"
            ),
        ]
        whiteboard_hint = self._active_whiteboard_context_hint()
        if whiteboard_hint:
            sections.append(self._format_system_hint(whiteboard_hint))
        manager=self.__dict__.get('music_manager')
        if manager is not None:
            from llm.music_context import music_context
            try:
                hint=music_context(manager,config.snapshot(),self.whiteboard_manager)
            except Exception as exc:
                log_event(logger,logging.WARNING,'music.context_unavailable',error_type=type(exc).__name__)
                hint='音樂工具目前無法讀取狀態，請勿宣稱已生成或播放；一般對話可繼續。'
            sections.append(self._format_system_hint(hint))
        if text:
            sections.append(text)
        return "\n".join(section for section in sections if section)

    def _active_whiteboard_context_hint(self) -> str | None:
        manager = getattr(self, "whiteboard_manager", None)
        if manager is None:
            return None
        try:
            active = manager.get_active()
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "whiteboard.active_hint_failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return None
        if not active:
            return None
        title = active.get("title") or "未命名白板"
        content_type = active.get("content_type") or "unknown"
        content_id = active.get("content_id") or ""
        id_text = f"，content_id={content_id}" if content_id else ""
        visibility_hint = (
            "白板目前設定為隱藏，UI 套用後會露出角色；可用 whiteboard tool 的 restore 恢復。"
            if active.get("hidden", False)
            else "白板目前設定為顯示，成功呈現時覆蓋左側角色舞台；可用 hide 暫時隱藏。"
        )
        html_hint = (
            "這是可直接操作的互動式 HTML；修改其原始檔後，使用 whiteboard tool 的 reload "
            "並帶入目前 content_id；reload 保留隱藏狀態，需要試玩時再 restore。"
            if content_type == "html"
            else ""
        )
        return (
            "UI 白板目前保留一份 active content。"
            f"目前白板內容是 {content_type}「{title}」{id_text}。"
            f"{visibility_hint}"
            "這是持久化狀態，不是螢幕截圖或 renderer 成功回報，也不能得知遊戲即時畫面。"
            "如果這張白板已不符合接下來的對話，或使用者想恢復人物畫面，"
            "可以先 hide 保留內容；明確要求關閉或內容過期／敏感時 close，新的內容用 show-* 替換。"
            "如果它仍有幫助，請保留內容。"
            f"{html_hint}"
        )

    def _store_pending_interrupt_context(
        self,
        *,
        keyword: str,
        interrupted_state: State,
        playback_snapshot: PlaybackProgressSnapshot | None,
    ) -> None:
        context = PendingInterruptContext(
            created_at=time.time(),
            keyword=keyword,
            interrupted_state=interrupted_state.name,
            playback_snapshot=playback_snapshot,
        )
        with self.pending_interrupt_context_lock:
            self.pending_interrupt_context = context

    def _consume_pending_interrupt_notice(self) -> str | None:
        with self.pending_interrupt_context_lock:
            context = self.pending_interrupt_context
            if context is None:
                return None
            if time.time() - context.created_at > _INTERRUPT_CONTEXT_TTL_SECONDS:
                self.pending_interrupt_context = None
                return None
            self.pending_interrupt_context = None

        return self._format_pending_interrupt_notice(context)

    def _format_pending_interrupt_notice(self, context: PendingInterruptContext) -> str:
        snapshot = context.playback_snapshot
        if snapshot is None or snapshot.status == "queued":
            return (
                f"上一輪語音回覆在開始播放前或剛開始播放時，就被使用者以喚醒詞「{context.keyword}」打斷。"
                "請不要假設使用者已聽到上一輪回覆內容。"
            )

        sentence_excerpt = self._excerpt_text(snapshot.sentence_text, max_chars=30)
        heard_excerpt = self._excerpt_text(snapshot.heard_text, max_chars=24)
        if heard_excerpt:
            return (
                f"上一輪語音回覆在播放到「{sentence_excerpt}」這一句的「{heard_excerpt}」附近時，"
                f"被使用者以喚醒詞「{context.keyword}」打斷。"
                "後續語音內容使用者不一定聽到，請不要假設使用者已知未播完的內容。"
            )

        if sentence_excerpt:
            return (
                f"上一輪語音回覆在播放「{sentence_excerpt}」這一句附近時，"
                f"被使用者以喚醒詞「{context.keyword}」打斷。"
                "後續語音內容使用者不一定聽到，請不要假設使用者已知未播完的內容。"
            )

        return (
            f"上一輪語音回覆被使用者以喚醒詞「{context.keyword}」打斷。"
            "後續語音內容使用者不一定聽到，請不要假設使用者已知未播完的內容。"
        )

    @staticmethod
    def _excerpt_text(text: str | None, max_chars: int = 24) -> str:
        if not text:
            return ""
        compact = " ".join(text.split())
        if len(compact) <= max_chars:
            return compact
        return compact[: max_chars - 1].rstrip() + "…"

    def _build_utterance_id(self) -> str:
        return datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    def _presence_enabled(self) -> bool:
        enabled = config.get("presence_detection", "enabled", default=True)
        return self._bool_config_value(enabled, default=True)

    def _schedule_enabled(self) -> bool:
        enabled = config.get("schedule", "enabled", default=True)
        return self._bool_config_value(enabled, default=True)

    @staticmethod
    def _bool_config_value(value, *, default: bool = True) -> bool:
        return parse_bool(value, default=default)

    def _whiteboard_enabled(self) -> bool:
        enabled = config.get("whiteboard", "enabled", default=True)
        return self._bool_config_value(enabled, default=True)

    def _resolve_schedule_state_dir(self) -> str:
        return config.get("schedule", "state_dir", default="schedule_state") or "schedule_state"

    @staticmethod
    def _int_config_value(value, *, default: int, minimum: int = 1) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            parsed = default
        return max(minimum, parsed)

    def _resolve_schedule_claim_timeout_seconds(self) -> float:
        raw_timeout = config.get("schedule", "claim_timeout_seconds", default=600.0)
        try:
            timeout = float(raw_timeout)
        except (TypeError, ValueError):
            timeout = 600.0
        return max(1.0, timeout)

    def _resolve_schedule_poll_interval_seconds(self) -> float:
        raw_interval = config.get("schedule", "poll_interval_seconds", default=1.0)
        try:
            interval = float(raw_interval)
        except (TypeError, ValueError):
            interval = 1.0
        return max(0.25, interval)

    def _resolve_schedule_miss_grace_seconds(self) -> float:
        raw_grace = config.get("schedule", "miss_grace_seconds", default=5.0)
        try:
            grace = float(raw_grace)
        except (TypeError, ValueError):
            grace = 5.0
        return max(0.0, grace)

    def _resolve_pending_report_availability_limit(self) -> int:
        raw_limit = config.get("schedule", "pending_report_availability_per_prompt", default=2)
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            limit = 2
        return max(1, min(limit, 5))

    def _create_schedule_manager(self) -> ScheduleManager:
        return ScheduleManager(
            self.app_dir,
            state_dir=self._resolve_schedule_state_dir(),
            claim_timeout_seconds=self._resolve_schedule_claim_timeout_seconds(),
            miss_grace_seconds=self._resolve_schedule_miss_grace_seconds(),
        )

    def _resolve_whiteboard_state_dir(self) -> str:
        return config.get("whiteboard", "state_dir", default="whiteboard_state") or "whiteboard_state"

    def _resolve_whiteboard_payload_dir(self) -> str:
        return (
            config.get(
                "whiteboard",
                "tool_payload_dir",
                default="agent_workspace/tool_payloads/whiteboard",
            )
            or "agent_workspace/tool_payloads/whiteboard"
        )

    def _create_whiteboard_manager(self) -> WhiteboardManager | None:
        if not self._whiteboard_enabled():
            return None
        return WhiteboardManager(
            self.app_dir,
            state_dir=self._resolve_whiteboard_state_dir(),
            payload_root=self._resolve_app_path(
                self._resolve_whiteboard_payload_dir(),
                "agent_workspace/tool_payloads/whiteboard",
            ),
            max_markdown_bytes=self._int_config_value(
                config.get("whiteboard", "max_markdown_bytes", default=DEFAULT_MAX_MARKDOWN_BYTES),
                default=DEFAULT_MAX_MARKDOWN_BYTES,
            ),
            max_image_bytes=self._int_config_value(
                config.get("whiteboard", "max_image_bytes", default=DEFAULT_MAX_IMAGE_BYTES),
                default=DEFAULT_MAX_IMAGE_BYTES,
            ),
            max_image_pixels=self._int_config_value(
                config.get("whiteboard", "max_image_pixels", default=DEFAULT_MAX_IMAGE_PIXELS),
                default=DEFAULT_MAX_IMAGE_PIXELS,
            ),
            max_html_bytes=self._int_config_value(
                config.get("whiteboard", "max_html_bytes", default=DEFAULT_MAX_HTML_BYTES),
                default=DEFAULT_MAX_HTML_BYTES,
            ),
            html_daily_minutes=config.get('whiteboard', 'html_daily_minutes', default=30),
            music_daily_minutes=config.get('whiteboard', 'music_daily_minutes', default=30),
        )

    def _bootstrap_schedule_tool(self) -> None:
        rel_tool_path = config.get(
            "schedule",
            "tool_path",
            default="agent_workspace/tools/schedule_tool.py",
        ) or "agent_workspace/tools/schedule_tool.py"
        destination = self._resolve_app_path(rel_tool_path, "agent_workspace/tools/schedule_tool.py")
        template = os.path.join(
            self.app_dir,
            "agent_workspace_template",
            "tools",
            "schedule_tool.py",
        )
        try:
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            if os.path.exists(template):
                shutil.copy2(template, destination)
            payload_dir = config.get(
                "schedule",
                "tool_payload_dir",
                default="agent_workspace/tool_payloads/schedule",
            ) or "agent_workspace/tool_payloads/schedule"
            os.makedirs(self._resolve_app_path(payload_dir, "agent_workspace/tool_payloads/schedule"), exist_ok=True)
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "schedule.tool_bootstrap_failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )

    def _bootstrap_whiteboard_tool(self) -> None:
        if not self._whiteboard_enabled():
            return
        rel_tool_path = config.get(
            "whiteboard",
            "tool_path",
            default="agent_workspace/tools/whiteboard_tool.py",
        ) or "agent_workspace/tools/whiteboard_tool.py"
        destination = self._resolve_app_path(rel_tool_path, "agent_workspace/tools/whiteboard_tool.py")
        template = os.path.join(
            self.app_dir,
            "agent_workspace_template",
            "tools",
            "whiteboard_tool.py",
        )
        try:
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            if os.path.exists(template):
                shutil.copy2(template, destination)
            os.makedirs(
                self._resolve_app_path(
                    self._resolve_whiteboard_payload_dir(),
                    "agent_workspace/tool_payloads/whiteboard",
                ),
                exist_ok=True,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "whiteboard.tool_bootstrap_failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )

    def _resolve_presence_ttl_seconds(self) -> float:
        raw_ttl = config.get("presence_detection", "ttl_seconds", default=300.0)
        try:
            ttl = float(raw_ttl)
        except (TypeError, ValueError):
            ttl = 300.0
        return max(0.0, ttl)

    def _heartbeat_enabled(self) -> bool:
        enabled = config.get("heartbeat", "enabled", default=True)
        return self._bool_config_value(enabled, default=True)

    @staticmethod
    def _heartbeat_within_active_window(now: datetime | None = None) -> bool:
        current_time = (now or datetime.now()).time()
        start = current_time.replace(
            hour=_HEARTBEAT_ACTIVE_START_HOUR,
            minute=0,
            second=0,
            microsecond=0,
        )
        end = current_time.replace(
            hour=_HEARTBEAT_ACTIVE_END_HOUR,
            minute=0,
            second=0,
            microsecond=0,
        )
        return start <= current_time < end

    def _resolve_heartbeat_interval_seconds(self) -> float:
        raw_minutes = config.get("heartbeat", "interval_minutes", default=10) or 10
        try:
            minutes = float(raw_minutes)
        except (TypeError, ValueError):
            minutes = 10.0
        if minutes <= 0:
            minutes = 10.0
        return max(10.0, minutes * 60.0)

    @staticmethod
    def _format_heartbeat_interval_text(interval_seconds: float) -> str:
        if interval_seconds < 60:
            return f"每{int(round(interval_seconds))}秒"

        interval_minutes = interval_seconds / 60.0
        if float(interval_minutes).is_integer():
            return f"每{int(interval_minutes)}分鐘"
        return f"每{interval_minutes:.1f}分鐘"

    def _reset_heartbeat_nop_streak(self) -> None:
        self._heartbeat_consecutive_nop_count = 0

    def _mark_session_activity(self) -> None:
        self.last_session_activity_time = time.monotonic()

    def _mark_user_interaction(self) -> None:
        now = time.monotonic()
        self.last_interaction_time = now
        self.last_session_activity_time = now
        self._reset_heartbeat_nop_streak()

    async def _cancel_heartbeat_llm_client_until(self, deadline: float) -> None:
        if self.llm_client is None:
            return

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return

        cancel_task = asyncio.create_task(self.llm_client.cancel())
        done, _ = await asyncio.wait({cancel_task}, timeout=remaining)
        if cancel_task in done:
            try:
                cancel_task.result()
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.debug("Failed to cancel LLM client while preempting heartbeat.", exc_info=True)
            return

        cancel_task.cancel()
        log_event(
            logger,
            logging.WARNING,
            "heartbeat.preempt_cancel_timeout",
            timeout_seconds=_HEARTBEAT_PREEMPT_TIMEOUT,
        )

    async def _handle_heartbeat_nop(self, heartbeat_id: str) -> None:
        self._heartbeat_consecutive_nop_count += 1
        log_event(
            logger,
            logging.INFO,
            "heartbeat.noop",
            heartbeat_id=heartbeat_id,
            consecutive_nops=self._heartbeat_consecutive_nop_count,
        )

        if self._heartbeat_consecutive_nop_count < _HEARTBEAT_NOP_SESSION_REFRESH_THRESHOLD:
            return

        self._heartbeat_consecutive_nop_count = 0
        log_event(
            logger,
            logging.INFO,
            "heartbeat.noop_refresh_requested",
            heartbeat_id=heartbeat_id,
            threshold=_HEARTBEAT_NOP_SESSION_REFRESH_THRESHOLD,
        )
        try:
            await self._refresh_session_async()
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "heartbeat.noop_refresh_failed",
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
        else:
            log_event(
                logger,
                logging.INFO,
                "heartbeat.noop_refresh_completed",
                heartbeat_id=heartbeat_id,
                threshold=_HEARTBEAT_NOP_SESSION_REFRESH_THRESHOLD,
            )

    def _request_heartbeat_cancel(self, *, reason: str = "cancelled") -> bool:
        cancel_event = self._heartbeat_cancel_event
        if not self._heartbeat_active or cancel_event is None:
            return False

        self._heartbeat_cancel_reason = reason

        if threading.current_thread() is self.async_thread:
            cancel_event.set()
            return True

        if (
            self.async_loop is not None
            and self.async_thread is not None
            and hasattr(self.async_thread, "is_alive")
            and self.async_thread.is_alive()
        ):
            try:
                self.async_loop.call_soon_threadsafe(cancel_event.set)
                return True
            except Exception:
                pass

        try:
            cancel_event.set()
        except Exception:
            return False
        return True

    async def _preempt_heartbeat_if_needed(self):
        if not self._heartbeat_active:
            return

        log_event(
            logger,
            logging.DEBUG,
            "heartbeat.preempt_requested",
            state=self.sm.current_state.name,
        )
        deadline = time.monotonic() + _HEARTBEAT_PREEMPT_TIMEOUT
        self._request_heartbeat_cancel(reason="preempted")
        await self._cancel_heartbeat_llm_client_until(deadline)
        while self._heartbeat_active and time.monotonic() < deadline:
            await asyncio.sleep(0.05)

        if self._heartbeat_active:
            log_event(
                logger,
                logging.WARNING,
                "heartbeat.preempt_timeout",
                timeout_seconds=_HEARTBEAT_PREEMPT_TIMEOUT,
            )
            return

        log_event(logger, logging.DEBUG, "heartbeat.preempt_completed")

    def _has_active_request(self) -> bool:
        future = self.state_context["current_llm_future"]
        return future is not None and not future.done()

    def is_busy(self) -> bool:
        return self.sm.current_state not in (State.IDLE_LISTEN, State.HOT_LISTEN)

    def can_accept_text_message(self) -> bool:
        with self.request_lock:
            return (
                not self._shutdown_started
                and not self._backend_switch_in_progress
                and not self._has_active_request()
                and not self.is_busy()
            )

    def can_change_backend(self) -> bool:
        with self.request_lock:
            return (
                not self._shutdown_started
                and not self._backend_switch_in_progress
                and not self._has_active_request()
                and not self.is_busy()
                and not self._heartbeat_active
                and not self._session_refresh_in_progress
            )

    def _try_begin_backend_switch(self) -> bool:
        with self.request_lock:
            if (
                self._shutdown_started
                or self._backend_switch_in_progress
                or self._has_active_request()
                or self.is_busy()
                or self._heartbeat_active
                or self._session_refresh_in_progress
            ):
                return False
            self._backend_switch_in_progress = True
            return True

    def _finish_backend_switch(self, candidate=None) -> None:
        with self.request_lock:
            if candidate is None or self._backend_switch_candidate is candidate:
                self._backend_switch_candidate = None
            self._backend_switch_in_progress = False

    def _register_request(self, future, llm_client):
        with self.request_lock:
            self.state_context["current_llm_future"] = future
            self.state_context["current_llm_client"] = llm_client

    def _next_voice_execution_generation(self) -> int:
        with self.voice_execution_lock:
            self.voice_execution_generation += 1
            return self.voice_execution_generation

    def _current_voice_execution_generation(self) -> int:
        with self.voice_execution_lock:
            return self.voice_execution_generation

    def _invalidate_voice_execution(self, *, reason: str) -> int:
        generation = self._next_voice_execution_generation()
        log_event(
            logger,
            logging.DEBUG,
            "voice.execution_generation_invalidated",
            generation=generation,
            reason=reason,
        )
        return generation

    def _is_voice_execution_current(self, generation: int | None) -> bool:
        if generation is None:
            return True
        return generation == self._current_voice_execution_generation()

    def _should_continue_voice_execution(
        self,
        generation: int | None,
        *,
        utterance_id: str,
        stage: str,
    ) -> bool:
        if self.sm.current_state == State.SENDING and self._is_voice_execution_current(generation):
            return True

        log_event(
            logger,
            logging.INFO,
            "voice.execution_stale_dropped",
            utterance_id=utterance_id,
            generation=generation,
            current_generation=self._current_voice_execution_generation(),
            state=self.sm.current_state.name,
            stage=stage,
        )
        return False

    def _submit_request(
        self,
        request_coro,
        llm_client,
        *,
        source: TurnSource | str = TurnSource.VOICE,
        request_id: str | None = None,
        pipeline_lease=None,
    ):
        future_holder = {}
        request_generation = None
        turn_id = None
        guard_entered = False

        async def guarded_request():
            nonlocal guard_entered
            guard_entered = True
            current_task = asyncio.current_task()
            previous_task = getattr(self, "_active_request_task", None)
            context_token = _REQUEST_CONTEXT_GENERATION.set(request_generation)
            turn_token = _REQUEST_CONTEXT_TURN_ID.set(turn_id)
            request_started = False
            try:
                if (
                    previous_task is not None
                    and previous_task is not current_task
                    and previous_task.get_loop() is asyncio.get_running_loop()
                    and not previous_task.done()
                ):
                    previous_done = asyncio.Event()
                    previous_task.add_done_callback(lambda _task: previous_done.set())
                    try:
                        await asyncio.wait_for(
                            previous_done.wait(),
                            timeout=_PREVIOUS_REQUEST_DRAIN_TIMEOUT_SECONDS,
                        )
                    except asyncio.TimeoutError:
                        log_event(
                            logger,
                            logging.WARNING,
                            "llm.previous_request_drain_timeout",
                            request_id=request_id,
                            timeout_seconds=_PREVIOUS_REQUEST_DRAIN_TIMEOUT_SECONDS,
                        )
                await self._preempt_heartbeat_if_needed()
                if not self._is_current_request_context():
                    return None
                if self.interrupt_signal is not None:
                    self.interrupt_signal.clear()
                self._active_request_task = current_task
                self._active_request_generation = request_generation
                request_started = True
                return await request_coro
            finally:
                if not request_started:
                    request_coro.close()
                if getattr(self, "_active_request_task", None) is current_task:
                    self._active_request_task = None
                    self._active_request_generation = None
                if turn_id is not None:
                    self._complete_pipeline_turn(turn_id)
                _REQUEST_CONTEXT_TURN_ID.reset(turn_token)
                _REQUEST_CONTEXT_GENERATION.reset(context_token)
                self._clear_request(future_holder.get("future"))

        def close_unstarted_request(future):
            if not guard_entered:
                request_coro.close()
                self._complete_pipeline_turn(turn_id, outcome="cancelled")
                self._clear_request(future)

        def on_request_done(future):
            if future.cancelled() and loop is not None:
                try:
                    loop.call_soon_threadsafe(close_unstarted_request, future)
                except RuntimeError:
                    if not guard_entered:
                        request_coro.close()

        with self.request_lock:
            if self._shutdown_started or self._backend_switch_in_progress:
                if pipeline_lease is not None:
                    self._complete_pipeline_turn(
                        pipeline_lease.context.turn_id,
                        outcome="submit_rejected",
                    )
                request_coro.close()
                raise RuntimeError("LLM backend is switching or shutting down.")
            if pipeline_lease is None:
                start_result = self.pipeline_runtime.begin_turn(
                    source,
                    request_id=request_id,
                    config_snapshot=self._pipeline_config_snapshot(),
                )
                if not start_result.decision.accepted or start_result.lease is None:
                    request_coro.close()
                    raise RuntimeError(
                        f"Pipeline runtime is busy: {start_result.decision.reason}"
                    )
                pipeline_lease = start_result.lease
            active_lease = self.pipeline_runtime.active
            if (
                active_lease is None
                or active_lease.context.turn_id
                != pipeline_lease.context.turn_id
            ):
                request_coro.close()
                self._complete_pipeline_turn(
                    pipeline_lease.context.turn_id,
                    outcome="stale_before_submit",
                )
                raise RuntimeError("Pipeline Turn is no longer active.")
            request_generation = int(
                pipeline_lease.context.response_generation
            )
            turn_id = pipeline_lease.context.turn_id
            self._request_generation = max(
                self._request_generation,
                request_generation,
            )
            self._flush_pending_cancel_metrics()
            self.audio_player.set_response_generation(request_generation)
            self._active_request_started_at = time.monotonic()
            self._active_request_first_token_received = False
            loop = self.async_loop
            try:
                future = self._submit_coroutine(guarded_request())
            except Exception:
                self._active_request_started_at = 0.0
                self._active_request_first_token_received = False
                if turn_id is not None:
                    self._complete_pipeline_turn(turn_id, outcome="submit_failed")
                request_coro.close()
                raise
            future_holder["future"] = future
            self.state_context["current_llm_future"] = future
            self.state_context["current_llm_client"] = llm_client
            self.state_context["current_request_generation"] = request_generation
            future.add_done_callback(on_request_done)
            return future

    def _complete_pipeline_turn(self, turn_id: str, *, outcome: str = "completed") -> bool:
        completed = self.pipeline_runtime.complete(turn_id, outcome=outcome)
        terminal_outcome = self.pipeline_runtime.terminal_outcome(turn_id)
        if completed or terminal_outcome != "cancelled":
            self._emit_pipeline_metrics(turn_id)
        elif not getattr(self, "voice_input_enabled", True) and self._pending_cancel_trace_id == turn_id:
            self._flush_pending_cancel_metrics()
        return completed

    def _flush_pending_cancel_metrics(self) -> bool:
        lock = getattr(self, "_cancel_metrics_lock", None)
        if lock is not None:
            with lock:
                pending_turn_id = self._pending_cancel_trace_id
                self._pending_cancel_trace_id = None
        else:
            pending_turn_id = self._pending_cancel_trace_id
            self._pending_cancel_trace_id = None
        if not pending_turn_id:
            return False
        software_silent_at = getattr(
            self.audio_player,
            "software_silent_at",
            None,
        )
        if isinstance(software_silent_at, (int, float)):
            self.pipeline_runtime.mark_turn(
                pending_turn_id,
                "software_silent_at",
                timestamp=software_silent_at,
            )
        return self._emit_cancelled_pipeline_metrics(pending_turn_id)

    def _emit_pipeline_metrics(self, turn_id: str) -> bool:
        record = self.pipeline_runtime.consume_metric_record(turn_id)
        if record is None:
            return False
        log_event(
            logger,
            logging.INFO,
            "pipeline.turn_metrics",
            turn_id=turn_id,
            outcome=record.outcome,
            completed=(record.outcome == "completed"),
            **record.snapshot.get("metrics_ms", {}),
        )
        return True

    def _emit_cancelled_pipeline_metrics(self, turn_id: str) -> bool:
        return self._emit_pipeline_metrics(turn_id)

    @staticmethod
    def _pipeline_config_snapshot() -> dict:
        return {
            "stt": config.get("whisper", "backend", default="local"),
            "llm": config.get("llm", "active_backend"),
            "tts": config.get("tts", "backend", default="edge"),
        }

    def _is_current_request_context(self) -> bool:
        request_generation = _REQUEST_CONTEXT_GENERATION.get()
        if request_generation is None:
            return True
        with self.request_lock:
            return self.state_context.get("current_request_generation") == request_generation

    def _clear_interrupt_signal(self):
        signal = self.interrupt_signal
        if signal is None:
            return

        if threading.current_thread() is self.async_thread:
            signal.clear()
            return

        if (
            self.async_loop is not None
            and self.async_thread is not None
            and hasattr(self.async_thread, "is_alive")
            and self.async_thread.is_alive()
        ):
            cleared = threading.Event()

            def clear_signal():
                try:
                    signal.clear()
                finally:
                    cleared.set()

            try:
                self.async_loop.call_soon_threadsafe(clear_signal)
                if cleared.wait(timeout=1.0):
                    return
            except Exception:
                pass

        try:
            signal.clear()
        except Exception:
            pass

    def _mark_active_request_first_token_received(self):
        with self.request_lock:
            if self._active_request_started_at <= 0:
                return
            self._active_request_first_token_received = True

    def _should_suppress_wake_word_interrupt(self) -> tuple[bool, float]:
        if self.sm.current_state != State.SENDING:
            return False, 0.0

        with self.request_lock:
            started_at = self._active_request_started_at
            first_token_received = self._active_request_first_token_received

        if started_at <= 0 or first_token_received:
            return False, 0.0

        request_age = time.monotonic() - started_at
        return request_age < _REQUEST_INTERRUPT_GRACE_SECONDS, request_age

    @staticmethod
    def _should_retry_transcript_locally(text: str) -> bool:
        return text == NOISY_TRANSCRIPT_PLACEHOLDER

    @staticmethod
    def _is_stream_activity_keepalive(chunk: str) -> bool:
        return chunk == STREAM_ACTIVITY_KEEPALIVE

    @staticmethod
    def _classify_backend_error_response(response: str) -> str | None:
        stripped = (response or "").strip()
        if not stripped:
            return None
        lowered = stripped.lower()
        if any(lowered.startswith(prefix.lower()) for prefix in _BACKEND_ERROR_RESPONSE_PREFIXES):
            return "client_error_text"
        if any(needle in lowered for needle in _BACKEND_ERROR_RESPONSE_NEEDLES):
            return "client_error_text"
        return None

    def _hot_listen_enabled(self) -> bool:
        if not getattr(self, 'voice_input_enabled', True):
            return False
        enabled = config.get("hot_listen", "enabled", default=True)
        return self._bool_config_value(enabled, default=True)

    def _effective_hot_listen_timeout(self) -> float:
        timeout = config.get("hot_listen", "timeout_seconds", default=_HOT_LISTEN_TIMEOUT_FALLBACK_SECONDS)
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = _HOT_LISTEN_TIMEOUT_FALLBACK_SECONDS
        if timeout <= 0:
            timeout = _HOT_LISTEN_TIMEOUT_FALLBACK_SECONDS
        timeout = min(max(timeout, _HOT_LISTEN_TIMEOUT_MIN_SECONDS), _HOT_LISTEN_TIMEOUT_MAX_SECONDS)
        return timeout if self._hot_listen_enabled() else 0.0

    def apply_hot_listen_settings(self):
        self.sm.hot_listen_timeout = self._effective_hot_listen_timeout()
        log_event(
            logger,
            logging.INFO,
            "hot_listen.settings_applied",
            enabled=self._hot_listen_enabled(),
            timeout_seconds=self.sm.hot_listen_timeout,
        )
        if self.sm.current_state == State.HOT_LISTEN and self.sm.hot_listen_timeout <= 0:
            self._update_state(State.IDLE_LISTEN)

    def apply_heartbeat_settings(self):
        self.heartbeat.interval_seconds = self._resolve_heartbeat_interval_seconds()
        enabled = self._heartbeat_enabled()
        log_event(
            logger,
            logging.INFO,
            "heartbeat.settings_applied",
            enabled=enabled,
            interval_seconds=self.heartbeat.interval_seconds,
            active_hours=f"{_HEARTBEAT_ACTIVE_START_HOUR:02d}:00-{_HEARTBEAT_ACTIVE_END_HOUR:02d}:00",
        )

        if not enabled:
            self._request_heartbeat_cancel(reason="cancelled")
            if self.async_loop and self.heartbeat.is_enabled:
                self.heartbeat.stop(self.async_loop).result(timeout=5)
            return

        if self.async_loop and not self.heartbeat.is_enabled:
            self.heartbeat.start(self.async_loop).result(timeout=2)

    def apply_schedule_settings(self):
        enabled = self._schedule_enabled()
        log_event(
            logger,
            logging.INFO,
            "schedule.settings_applied",
            enabled=enabled,
            poll_interval_seconds=self.schedule_poller.interval_seconds,
        )
        if not enabled:
            if self.async_loop and self.schedule_poller.is_enabled:
                self.schedule_poller.stop(self.async_loop).result(timeout=5)
            return
        if self.async_loop and not self.schedule_poller.is_enabled:
            self.schedule_poller.start(self.async_loop).result(timeout=2)

    @staticmethod
    def _normalize_timeout_seconds(raw_timeout, fallback: float) -> float:
        try:
            timeout = float(raw_timeout)
        except (TypeError, ValueError):
            timeout = float(fallback)
        if not math.isfinite(timeout) or timeout <= 0:
            timeout = float(fallback)
        return timeout

    def _resolve_llm_timeout_seconds(self, key: str, *, fallback: float = 90.0) -> float:
        legacy_timeout = self._normalize_timeout_seconds(
            config.get("llm", "response_timeout_seconds", default=fallback),
            fallback,
        )
        raw_timeout = config.get("llm", key, default=legacy_timeout)
        return self._normalize_timeout_seconds(raw_timeout, legacy_timeout)

    @staticmethod
    def _normalize_positive_int(raw_value, fallback: int) -> int:
        try:
            value = int(raw_value)
        except (TypeError, ValueError, OverflowError):
            value = int(fallback)
        if value <= 0:
            value = int(fallback)
        return value

    def _next_llm_stream_timeout(
        self,
        first_token_received: bool,
        *,
        request_started_at: float | None = None,
        last_content_at: float | None = None,
        backend_progress_at: float | None = None,
    ) -> tuple[str, float]:
        if first_token_received:
            stage = "stream_idle"
            stage_limit = self._resolve_llm_timeout_seconds("stream_idle_timeout_seconds")
            stage_started_at = last_content_at
        else:
            stage = "first_token"
            stage_limit = self._resolve_llm_timeout_seconds("first_token_timeout_seconds")
            stage_started_at = request_started_at

        if request_started_at is None or stage_started_at is None:
            return stage, stage_limit

        now = time.monotonic()
        # Actual backend work renews the wait budget, even before final-answer
        # text arrives. A synthetic keepalive must never renew either deadline.
        progress_received = (
            isinstance(backend_progress_at, (int, float))
            and request_started_at <= backend_progress_at <= now
        )
        if progress_received:
            stage_started_at = max(stage_started_at, backend_progress_at)
        stage_remaining = stage_limit - (now - stage_started_at)
        total_limit = self._normalize_timeout_seconds(
            config.get("llm", "response_timeout_seconds", default=120.0),
            120.0,
        )
        response_started_at = request_started_at
        if progress_received:
            response_started_at = max(
                request_started_at, backend_progress_at, last_content_at or request_started_at
            )
        total_remaining = total_limit - (now - response_started_at)
        if stage_remaining <= total_remaining:
            return stage, max(0.0, stage_remaining)
        return "response", max(0.0, total_remaining)

    def _resolve_llm_failure_window_seconds(self) -> float:
        return self._normalize_timeout_seconds(
            config.get("llm", "failure_window_seconds", default=_LLM_FAILURE_WINDOW_SECONDS),
            _LLM_FAILURE_WINDOW_SECONDS,
        )

    def _resolve_llm_failure_threshold(self) -> int:
        return self._normalize_positive_int(
            config.get("llm", "failure_threshold", default=_LLM_FAILURE_THRESHOLD),
            _LLM_FAILURE_THRESHOLD,
        )

    def _resolve_llm_circuit_cooldown_seconds(self) -> float:
        return self._normalize_timeout_seconds(
            config.get("llm", "circuit_cooldown_seconds", default=_LLM_CIRCUIT_COOLDOWN_SECONDS),
            _LLM_CIRCUIT_COOLDOWN_SECONDS,
        )

    def _prune_llm_failures(self, *, now: float | None = None) -> None:
        current_time = time.monotonic() if now is None else now
        failure_window = self._resolve_llm_failure_window_seconds()
        while self._llm_failure_timestamps and current_time - self._llm_failure_timestamps[0] > failure_window:
            self._llm_failure_timestamps.popleft()

    def _record_llm_success(self) -> None:
        with self.request_lock:
            self._llm_failure_timestamps.clear()
            self._llm_circuit_open_until = 0.0
            self._llm_circuit_last_reason = None

    def _record_llm_failure(
        self,
        *,
        mode: str,
        reason: str,
        request_id: str | None = None,
    ) -> None:
        now = time.monotonic()
        with self.request_lock:
            self._prune_llm_failures(now=now)
            self._llm_failure_timestamps.append(now)
            failure_count = len(self._llm_failure_timestamps)
            threshold = self._resolve_llm_failure_threshold()
            circuit_opened = False
            if failure_count >= threshold:
                if self._llm_circuit_open_until <= now:
                    circuit_opened = True
                self._llm_circuit_open_until = now + self._resolve_llm_circuit_cooldown_seconds()
            self._llm_circuit_last_reason = reason
            retry_after = max(0.0, self._llm_circuit_open_until - now)

        log_event(
            logger,
            logging.WARNING,
            "llm.failure_recorded",
            mode=mode,
            request_id=request_id,
            reason=reason,
            recent_failures=failure_count,
            circuit_open=retry_after > 0,
            circuit_opened=circuit_opened,
            retry_after_seconds=f"{retry_after:.3f}",
        )

    def _get_llm_circuit_status(self) -> tuple[bool, float, str | None]:
        with self.request_lock:
            now = time.monotonic()
            self._prune_llm_failures(now=now)
            remaining = self._llm_circuit_open_until - now
            if remaining <= 0:
                self._llm_circuit_open_until = 0.0
                return False, 0.0, self._llm_circuit_last_reason
            return True, remaining, self._llm_circuit_last_reason

    def _should_skip_llm_request(self, *, mode: str, request_id: str | None = None) -> bool:
        is_open, retry_after, last_reason = self._get_llm_circuit_status()
        if not is_open:
            return False

        self._consume_pending_interrupt_notice()
        log_event(
            logger,
            logging.WARNING,
            "llm.request_skipped",
            mode=mode,
            request_id=request_id,
            reason="circuit_open",
            retry_after_seconds=f"{retry_after:.3f}",
            last_failure_reason=last_reason,
        )
        self.on_message("assistant", _LLM_CIRCUIT_OPEN_MESSAGE, update_existing=False)
        if mode == "voice" and self.sm.current_state == State.SENDING:
            self._submit_coroutine(self._speak_standalone_message_async(_LLM_CIRCUIT_OPEN_MESSAGE, target_state=State.IDLE_LISTEN))
        return True

    def _mark_collecting_started(self, *, speech_already_started: bool = False):
        now = time.monotonic()
        self._collecting_started_at = now
        self._speech_started_at = now if speech_already_started else 0.0

    def _force_terminate_llm_process(self, llm_client, *, reason: str) -> bool:
        owner = getattr(llm_client, '__dict__', {}).get('_process_job')
        if owner is not None:
            try:
                owner.close()
                return True
            except Exception:
                logger.exception('Failed to close owned backend process tree.')
                return False
        process = getattr(llm_client, "process", None)
        if process is None or getattr(process, "returncode", None) is not None:
            return False

        pid = getattr(process, "pid", None)
        killed = False
        if os.name == "nt" and isinstance(pid, int) and pid > 0:
            try:
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    check=False,
                )
                killed = True
            except Exception as exc:
                log_event(
                    logger,
                    logging.WARNING,
                    "llm.client_process_taskkill_failed",
                    client_type=type(llm_client).__name__,
                    pid=pid,
                    reason=reason,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )

        if not killed:
            try:
                process.kill()
                killed = True
            except Exception as exc:
                log_event(
                    logger,
                    logging.WARNING,
                    "llm.client_process_kill_failed",
                    client_type=type(llm_client).__name__,
                    pid=pid,
                    reason=reason,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
                return False

        log_event(
            logger,
            logging.WARNING,
            "llm.client_process_killed",
            client_type=type(llm_client).__name__,
            pid=pid,
            reason=reason,
        )
        return True

    @staticmethod
    def _remaining_shutdown_timeout(deadline: float | None, default: float = 5.0) -> float:
        if deadline is None:
            return default
        return max(0.0, deadline - time.monotonic())

    def _close_llm_client(self, llm_client, *, deadline: float | None = None):
        if llm_client is None:
            return

        with self.resource_cleanup_lock:
            if any(closed_client is llm_client for closed_client in self._closed_llm_clients):
                return
            self._closed_llm_clients.append(llm_client)

        loop = self.async_loop
        if loop is not None:
            try:
                loop_running = bool(loop.is_running())
            except Exception:
                loop_running = False
            if not loop_running:
                self._force_terminate_llm_process(llm_client, reason="event_loop_not_running")
                return

        future = None
        try:
            close_coro = llm_client.aclose()
            if loop is not None:
                future = self._submit_coroutine(close_coro)
                if hasattr(future, "result"):
                    future.result(
                        timeout=self._remaining_shutdown_timeout(deadline)
                    )
            else:
                asyncio.run(close_coro)
        except FutureTimeoutError:
            if future is not None and hasattr(future, "cancel"):
                future.cancel()
            log_event(
                logger,
                logging.WARNING,
                "llm.client_close_timeout",
                client_type=type(llm_client).__name__,
                timeout_seconds=5,
            )
            self._force_terminate_llm_process(llm_client, reason="close_timeout")
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "llm.client_close_failed",
                client_type=type(llm_client).__name__,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            self._force_terminate_llm_process(llm_client, reason="close_failed")

    def _close_tts_engine(self, *, deadline: float | None = None):
        with self.resource_cleanup_lock:
            if self._tts_engine_closed:
                return
            self._tts_engine_closed = True

        async_close = getattr(self.tts_engine, "aclose", None)
        loop = self.async_loop
        loop_running = False
        if loop is not None:
            try:
                loop_running = bool(loop.is_running())
            except Exception:
                loop_running = False
        if inspect.iscoroutinefunction(async_close) and loop_running:
            future = None
            try:
                future = self._submit_coroutine(async_close())
                if hasattr(future, "result"):
                    future.result(
                        timeout=self._remaining_shutdown_timeout(deadline)
                    )
                return
            except FutureTimeoutError:
                if future is not None:
                    future.cancel()
                log_event(
                    logger,
                    logging.WARNING,
                    "tts.engine_close_timeout",
                    backend=getattr(self.tts_engine, "backend", None),
                )
            except Exception:
                logger.exception("Failed to async close TTS engine.")

        close = getattr(self.tts_engine, "close", None)
        if close is None:
            return
        try:
            close()
        except Exception:
            logger.exception("Failed to close TTS engine.")

    def _begin_shutdown(self):
        transcriber_close = getattr(getattr(self, "transcriber", None), "close", None)
        if callable(transcriber_close):
            transcriber_close()
        with self.request_lock:
            self._shutdown_started = True
            clients = [self.llm_client, self._backend_switch_candidate]
        unique_clients = []
        for client in clients:
            if client is not None and not any(existing is client for existing in unique_clients):
                unique_clients.append(client)
        return unique_clients

    def _stop_periodic_services_until(self, deadline: float) -> None:
        loop = self.async_loop
        if loop is None:
            return

        operations = []
        for name, service, timeout_event, failure_event in (
            (
                "schedule",
                self.schedule_poller,
                "schedule.poller_stop_timeout",
                "schedule.poller_stop_failed",
            ),
            (
                "heartbeat",
                self.heartbeat,
                "heartbeat.stop_timeout",
                "heartbeat.stop_failed",
            ),
        ):
            if not service.is_enabled:
                continue
            try:
                operations.append(
                    (
                        name,
                        service.stop(loop),
                        timeout_event,
                        failure_event,
                    )
                )
            except Exception as exc:
                log_event(
                    logger,
                    logging.WARNING,
                    failure_event,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )

        for _name, future, timeout_event, failure_event in operations:
            timeout = self._remaining_shutdown_timeout(deadline)
            try:
                future.result(timeout=timeout)
            except FutureTimeoutError:
                if hasattr(future, "cancel"):
                    future.cancel()
                log_event(
                    logger,
                    logging.WARNING,
                    timeout_event,
                    timeout_seconds=_SHUTDOWN_ASYNC_TIMEOUT_SECONDS,
                )
            except Exception as exc:
                log_event(
                    logger,
                    logging.WARNING,
                    failure_event,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )

    def _stop_async_loop_and_join(self) -> bool:
        loop = self.async_loop
        thread = self.async_thread
        if loop is not None:
            try:
                # Queue the stop even if the loop thread has not reached
                # run_forever() yet; the callback will run as soon as it does.
                loop.call_soon_threadsafe(loop.stop)
            except Exception:
                pass
        if thread and hasattr(thread, "join") and thread is not threading.current_thread():
            try:
                thread.join(timeout=1)
            except Exception:
                pass
        if not thread or not hasattr(thread, "is_alive") or not thread.is_alive():
            self.async_loop = None
            self.async_thread = None
            return True
        return False

    def _clear_request(self, future=None):
        with self.request_lock:
            current_future = self.state_context["current_llm_future"]
            if future is not None and current_future is not future:
                return
            self.state_context["current_llm_future"] = None
            self.state_context["current_llm_client"] = None
            self.state_context["current_request_generation"] = None
            self._active_request_started_at = 0.0
            self._active_request_first_token_received = False

    @staticmethod
    def _normalize_response_chunk(
        full_response: str,
        pending_whitespace: str,
        chunk: str,
    ) -> tuple[str, str]:
        if not chunk:
            return "", pending_whitespace

        if not chunk.strip():
            return "", (pending_whitespace + chunk)[-_MAX_PENDING_RESPONSE_WHITESPACE:]

        body = chunk.lstrip()
        leading = chunk[: len(chunk) - len(body)]
        if not full_response:
            return body, ""

        prefix = VoiceAssistant._collapse_response_whitespace(
            pending_whitespace + leading,
            full_response,
        )
        return prefix + body, ""

    @staticmethod
    def _collapse_response_whitespace(whitespace: str, previous_text: str) -> str:
        if not whitespace:
            return ""
        if "\n" in whitespace or "\r" in whitespace:
            if previous_text.endswith("\n\n"):
                return ""
            if previous_text.endswith("\n"):
                return "\n"
            return "\n\n"
        if previous_text.endswith((" ", "\t", "\n", "\r")):
            return ""
        return " "

    def _create_current_llm_client(self):
        backend = config.get("llm", "active_backend")
        backend = self.backend_catalog.llm.resolve(backend).canonical_id
        backend_config = config.get("llm", backend, default={}) or {}
        try:
            client = create_llm_client(backend, **backend_config)
        except Exception:
            logger.exception(f"建立 LLM client 失敗，backend={backend}")
            raise

        log_event(
            logger,
            logging.INFO,
            "llm.client_ready",
            backend=backend,
        )
        return client

    @staticmethod
    def _client_supports_session_refresh(llm_client) -> bool:
        refresh_method = getattr(llm_client, "refresh_session", None)
        if not callable(refresh_method):
            return False
        if not isinstance(llm_client, BaseLLMClient):
            return True
        return getattr(type(llm_client), "refresh_session", None) is not BaseLLMClient.refresh_session

    def _submit_coroutine(self, coro):
        try:
            return asyncio.run_coroutine_threadsafe(coro, self.async_loop)
        except Exception:
            coro.close()
            raise

    def _ensure_async_loop(self, *, wait_until_ready: bool = False):
        if (
            self.async_loop is not None
            and self.async_thread is not None
            and hasattr(self.async_thread, "is_alive")
            and self.async_thread.is_alive()
        ):
            return

        self.async_loop = asyncio.new_event_loop()
        ready_event = threading.Event() if wait_until_ready else None
        self._async_loop_ready_event = ready_event
        self.async_thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self.async_thread.start()

        if ready_event is not None and not ready_event.wait(timeout=5):
            raise RuntimeError("Async event loop did not become ready in time.")

    def prepare_for_gui(self, status_callback=None):
        status = status_callback or (lambda _message: None)
        log_event(logger, logging.INFO, "startup_prepare.started")

        status("準備背景 async loop...")
        self._ensure_async_loop(wait_until_ready=True)

        status("準備 LLM backend...")
        llm_ready_future = self._submit_coroutine(self._ensure_llm_ready_async())

        status("準備 TTS backend...")
        tts_warmup_future = self._submit_tts_warmup_if_needed() if getattr(self, 'voice_output_enabled', True) else None

        if getattr(self, 'voice_input_enabled', True):
            status("載入 Whisper 語音辨識模型...")
            self._wait_for_transcriber_ready()
        if reason := getattr(self, 'voice_input_unavailable_reason', None):
            status(f'{reason}本次改用文字輸入。')

        status("等待 LLM backend ready...")
        if hasattr(llm_ready_future, "result"):
            try:
                llm_ready_future.result(timeout=_STARTUP_LLM_TIMEOUT_SECONDS)
            except FutureTimeoutError as exc:
                if hasattr(llm_ready_future, "cancel"):
                    llm_ready_future.cancel()
                raise RuntimeError(
                    "LLM backend did not become ready before startup timeout."
                ) from exc

        self._wait_for_tts_warmup(tts_warmup_future, status)

        status("預備完成，啟動 GUI...")
        log_event(logger, logging.INFO, "startup_prepare.completed")

    def _submit_tts_warmup_if_needed(self):
        if getattr(self.tts_engine, "warm_on_start", False) is not True:
            return None
        warm_up = getattr(self.tts_engine, "warm_up", None)
        if not callable(warm_up):
            log_event(
                logger,
                logging.WARNING,
                "tts.warmup_unavailable",
                backend=getattr(self.tts_engine, "backend", None),
            )
            return None
        log_event(
            logger,
            logging.INFO,
            "tts.warmup_submitted",
            backend=getattr(self.tts_engine, "backend", None),
        )
        return self._submit_coroutine(warm_up())

    def _wait_for_tts_warmup(self, warmup_future, status):
        if warmup_future is None:
            return

        status("載入 BlueMagpie TTS 模型...")
        try:
            response = warmup_future.result(timeout=_STARTUP_TTS_TIMEOUT_SECONDS)
        except FutureTimeoutError as exc:
            if hasattr(warmup_future, "cancel"):
                warmup_future.cancel()
            raise RuntimeError("TTS backend warmup timed out.") from exc
        if not response or not response.get("ok"):
            reason = response.get("reason") if isinstance(response, dict) else "unknown"
            error_type = response.get("error_type") if isinstance(response, dict) else None
            raise RuntimeError(
                f"BlueMagpie TTS warmup failed: {reason or error_type or 'unknown'}"
            )

        log_event(
            logger,
            logging.INFO,
            "tts.warmup_ready",
            backend=getattr(self.tts_engine, "backend", None),
            warmup_seconds=response.get("warmup_seconds"),
        )

    def _wait_for_transcriber_ready(self):
        wait_until_ready = getattr(self.transcriber, "wait_until_ready", None)
        if not callable(wait_until_ready):
            return

        deadline = time.monotonic() + _STARTUP_STT_TIMEOUT_SECONDS
        while True:
            if wait_until_ready(timeout=0.5):
                return

            load_error = getattr(self.transcriber, "load_error", None)
            if load_error is not None:
                if is_windows_app_control_block(load_error):
                    self._disable_blocked_voice_input(load_error)
                    self.transcriber.close()
                    self.transcriber = self.vad = self.wake_word = self.speaker_recognizer = None
                    return
                raise RuntimeError(f"Whisper model failed to load: {load_error}") from load_error
            if time.monotonic() >= deadline:
                raise RuntimeError("Whisper model did not load before startup timeout.")

    async def _ensure_llm_ready_async(self):
        return await self._ensure_specific_llm_ready_async(self.llm_client)

    async def _ensure_specific_llm_ready_async(self, llm_client):
        ensure_ready = getattr(llm_client, "ensure_ready", None)
        if callable(ensure_ready):
            result = ensure_ready()
            if inspect.isawaitable(result):
                return await result
            return result
        return True

    def _ensure_llm_client_ready_blocking(self, llm_client, *, timeout_seconds: float = 60.0):
        ready_coro = self._ensure_specific_llm_ready_async(llm_client)
        if self._shutdown_started:
            ready_coro.close()
            raise RuntimeError("Assistant is shutting down.")
        if (
            isinstance(self.async_loop, asyncio.AbstractEventLoop)
            and self.async_loop.is_running()
        ):
            future = self._submit_coroutine(ready_coro)
            if not hasattr(future, "result"):
                return True
            deadline = time.monotonic() + timeout_seconds
            while True:
                if self._shutdown_started:
                    if hasattr(future, "cancel"):
                        future.cancel()
                    raise RuntimeError("Assistant is shutting down.")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if hasattr(future, "cancel"):
                        future.cancel()
                    raise RuntimeError(
                        f"LLM backend did not become ready within {timeout_seconds:.0f} seconds."
                    )
                try:
                    return future.result(timeout=min(0.25, remaining))
                except FutureTimeoutError:
                    continue
        return asyncio.run(ready_coro)

    def set_callbacks(
        self,
        state_callback,
        message_callback,
        session_refresh_callback=None,
        schedule_change_callback=None,
        *,
        progress_callback=None,
    ):
        with self.callback_lock:
            self.state_callback = state_callback
            self.message_callback = message_callback
            self.session_refresh_callback = session_refresh_callback
            self.schedule_change_callback = schedule_change_callback
            self.progress_callback = progress_callback

    def clear_callbacks(self):
        self.set_callbacks(None, None, None, None)

    def on_state_change(self, state):
        with self.callback_lock:
            callback = self.state_callback
        if callback:
            callback(state)

    def on_message(
        self,
        role,
        text,
        *,
        update_existing: bool | None = None,
        speaker_name: str | None = None,
    ):
        with self.callback_lock:
            callback = self.message_callback
        if callback:
            callback_kwargs = {}
            if update_existing is not None:
                callback_kwargs["update_existing"] = update_existing
            if speaker_name is not None:
                callback_kwargs["speaker_name"] = speaker_name

            if callback_kwargs:
                callback(role, text, **callback_kwargs)
            else:
                callback(role, text)

    def on_agent_progress(self, key, update: AgentProgress | None, *, interrupted=False):
        with self.callback_lock:
            callback = getattr(self, "progress_callback", None)
        if callback:
            callback(key, update, interrupted=interrupted)

    @staticmethod
    def _open_chat_stream(client, prompt):
        if getattr(type(client), "send_message_with_progress", None) is not None:
            return client.send_message_with_progress(prompt)
        return client.send_message(prompt)

    def on_session_refreshed(self):
        self._mark_session_activity()
        with self.callback_lock:
            callback = self.session_refresh_callback
        if callback:
            callback()

    def on_schedule_changed(self):
        with self.callback_lock:
            callback = self.schedule_change_callback
        if callback:
            callback()

    async def _refresh_session_via_client_async(self) -> bool:
        refreshed = bool(await self.llm_client.refresh_session())
        if refreshed:
            self.on_session_refreshed()
        return refreshed

    def start(self):
        if self.running:
            logger.warning("Voice Assistant is already running.")
            return
        self.running = True
        log_event(
            logger,
            logging.INFO,
            "assistant.starting",
            backend=config.get("llm", "active_backend"),
            hot_listen_enabled=self._hot_listen_enabled(),
            hot_listen_timeout=self._effective_hot_listen_timeout(),
            input_sample_rate=config.get("audio", "input_sample_rate"),
            output_sample_rate=config.get("audio", "output_sample_rate"),
            runtime_mode=self.runtime_selection.mode.value,
        )
        self._ensure_async_loop()

        try:
            if self.voice_input_enabled:
                self.capture.start()
            self.audio_player.set_muted(self.output_muted)
            if self.voice_output_enabled:
                self.audio_player.start()

            if self.voice_input_enabled:
                self.perception_thread = threading.Thread(target=self._perception_loop, daemon=True)
                self.perception_thread.start()

            self.apply_hot_listen_settings()
            self._update_state(State.IDLE_LISTEN)
            logger.info("Voice Assistant started.")
            log_event(
                logger,
                logging.INFO,
                "assistant.ready",
                state=self.sm.current_state.name,
            )

            self._bootstrap_schedule_tool()
            self._bootstrap_whiteboard_tool()
            self._warm_up_llm()
            self.apply_heartbeat_settings()
            self.apply_schedule_settings()
        except Exception:
            self.running = False
            shutdown_clients = self._begin_shutdown()
            try:
                self.capture.stop()
            except Exception:
                pass
            try:
                self.audio_player.stop()
            except Exception:
                pass
            if self.async_loop and self.heartbeat.is_enabled:
                try:
                    self.heartbeat.stop(self.async_loop).result(timeout=5)
                except Exception:
                    pass
            if self.async_loop and self.schedule_poller.is_enabled:
                try:
                    self.schedule_poller.stop(self.async_loop).result(timeout=5)
                except Exception:
                    pass
            self._close_tts_engine()
            for llm_client in shutdown_clients:
                self._close_llm_client(llm_client)
            self._stop_async_loop_and_join()
            for thread in (self.perception_thread,):
                if thread and hasattr(thread, "join"):
                    try:
                        thread.join(timeout=1)
                    except Exception:
                        pass
            raise

    def _warm_up_llm(self):
        """Start ACP-capable clients in the background when available."""
        try:
            if hasattr(self.llm_client, '_start_acp') and self.async_loop:
                ready_event = getattr(self.llm_client, "_ready_event", None)
                process = getattr(self.llm_client, "process", None)
                receive_task = getattr(self.llm_client, "_receive_task", None)
                if (
                    isinstance(ready_event, asyncio.Event)
                    and ready_event.is_set()
                    and process is not None
                    and getattr(process, "returncode", None) is None
                    and not (receive_task is not None and receive_task.done())
                ):
                    return
                self._submit_coroutine(self.llm_client._start_acp())
                logger.info("LLM 預熱中（背景啟動 ACP）。")
        except Exception as e:
            logger.warning(f"LLM 預熱失敗（不影響功能）：{e}")

    def stop(self):
        log_event(
            logger,
            logging.INFO,
            "assistant.stopping",
            state=self.sm.current_state.name,
        )
        self.running = False
        shutdown_clients = self._begin_shutdown()
        self._request_heartbeat_cancel(reason="cancelled")
        if (
            self.user_activity_prompt_active
            or self.sm.current_state
            in [State.COLLECTING, State.SENDING, State.SPEAKING, State.HOT_LISTEN]
            or self._has_active_request()
        ):
            try:
                self.interrupt()
            except Exception:
                pass
        self.capture.stop()
        # Drain queued chunks so the perception thread can exit promptly after shutdown.
        try:
            audio_q = self.capture.get_audio_queue()
            while not audio_q.empty():
                try:
                    audio_q.get_nowait()
                except Exception:
                    break
        except Exception:
            pass
        self.audio_player.stop()
        shutdown_deadline = time.monotonic() + _SHUTDOWN_ASYNC_TIMEOUT_SECONDS
        self._stop_periodic_services_until(shutdown_deadline)
        self._close_tts_engine(deadline=shutdown_deadline)
        self._flush_pending_cancel_metrics()
        self._close_pipeline_runtime()
        for llm_client in shutdown_clients:
            self._close_llm_client(llm_client, deadline=shutdown_deadline)
        async_loop_stopped = self._stop_async_loop_and_join()
        for thread in (self.perception_thread,):
            if thread and hasattr(thread, "join"):
                try:
                    thread.join(timeout=1)
                except Exception:
                    pass
        if async_loop_stopped:
            logger.info("Voice Assistant stopped.")
        else:
            log_event(
                logger,
                logging.WARNING,
                "assistant.stop_incomplete",
                reason="async_thread_still_alive",
            )

    def _run_async_loop(self):
        asyncio.set_event_loop(self.async_loop)
        self.interrupt_signal = asyncio.Event()
        self.user_activity_interrupt_signal = asyncio.Event()
        if self._async_loop_ready_event is not None:
            self._async_loop_ready_event.set()
        self.async_loop.run_forever()

    def shutdown_prepared_resources(self):
        shutdown_clients = self._begin_shutdown()
        self._close_tts_engine()
        self._close_pipeline_runtime()
        for llm_client in shutdown_clients:
            self._close_llm_client(llm_client)
        self._stop_async_loop_and_join()

    def _close_pipeline_runtime(self) -> None:
        self._close_speaker_tasks()
        self.pipeline_runtime.close()

    def _close_speaker_tasks(self) -> None:
        with self._speaker_task_lock:
            self._speaker_tasks_closed = True
            active_future = self._speaker_active_future
            self._speaker_active_future = None
        if active_future is not None and not active_future.done():
            cancelled = active_future.cancel()
            log_event(
                logger,
                logging.DEBUG,
                "speaker_recognition.shutdown_requested",
                cancelled_before_start=cancelled,
                running=active_future.running(),
            )

    def _try_begin_session_refresh(self) -> bool:
        with self.request_lock:
            if self._shutdown_started or self._backend_switch_in_progress:
                return False
            with self.session_refresh_lock:
                if self._session_refresh_in_progress:
                    return False
                self._session_refresh_in_progress = True
                return True

    def _finish_session_refresh(self) -> None:
        with self.session_refresh_lock:
            self._session_refresh_in_progress = False

    async def _refresh_session_async(self, *, _guard_acquired: bool = False) -> bool:
        if not _guard_acquired and not self._try_begin_session_refresh():
            log_event(logger, logging.DEBUG, "llm.session_refresh_skipped", reason="already_in_progress")
            return False
        try:
            backend = config.get("llm", "active_backend")
            log_event(
                logger,
                logging.INFO,
                "llm.session_refresh_requested",
                backend=backend,
            )
            if self._client_supports_session_refresh(self.llm_client):
                return await self._refresh_session_via_client_async()

            old_client = self.llm_client
            self.llm_client = self._create_current_llm_client()
            if old_client is not None and hasattr(old_client, "aclose"):
                close_result = old_client.aclose()
                if asyncio.iscoroutine(close_result):
                    await close_result
            log_event(
                logger,
                logging.INFO,
                "llm.session_refresh_recreated_client",
                backend=backend,
            )
            self.on_session_refreshed()
            return True
        finally:
            self._finish_session_refresh()

    def _refresh_session(self):
        if not self._try_begin_session_refresh():
            log_event(logger, logging.DEBUG, "llm.session_refresh_skipped", reason="already_in_progress")
            return
        backend = config.get("llm", "active_backend")
        if self._client_supports_session_refresh(self.llm_client):
            try:
                self._submit_coroutine(self._refresh_session_async(_guard_acquired=True))
            except Exception:
                self._finish_session_refresh()
                raise
            return

        try:
            log_event(
                logger,
                logging.INFO,
                "llm.session_refresh_requested",
                backend=backend,
            )
            old_client = self.llm_client
            self.llm_client = self._create_current_llm_client()
            self._close_llm_client(old_client)
            log_event(
                logger,
                logging.INFO,
                "llm.session_refresh_recreated_client",
                backend=backend,
            )
            self.on_session_refreshed()
        finally:
            self._finish_session_refresh()

    def _update_state(self, state):
        if state == State.HOT_LISTEN and getattr(self, 'voice_paused', False):
            state = State.IDLE_LISTEN
        if state == State.COLLECTING:
            timeout_raw = config.get("llm", "session_timeout_minutes", default=5)
            try:
                timeout_mins = max(0.0, float(timeout_raw))
            except (TypeError, ValueError):
                timeout_mins = 5.0
            if time.monotonic() - self.last_session_activity_time > timeout_mins * 60:
                logger.info(f"Session 已超過 {timeout_mins} 分鐘未活動，自動刷新...")
                self._refresh_session()
        else:
            self._collecting_started_at = 0.0
            self._speech_started_at = 0.0

        if state != State.IDLE_LISTEN and threading.current_thread() is not self.async_thread:
            self._request_heartbeat_cancel(reason="preempted")

        if state == State.HOT_LISTEN:
            self._begin_hot_listen_audio_guard(reason="enter_hot_listen")

        if state in [State.IDLE_LISTEN, State.HOT_LISTEN]:
            with self.component_lock:
                self._reset_audio_pipeline_locked(clear_pre_roll=True)
        elif state != State.COLLECTING:
            with self.component_lock:
                self._clear_pending_endpoint_locked()

        self.sm.transition(state)
        self.on_state_change(state)

    def interrupt(
        self,
        *,
        resume_collecting: bool = False,
        source: str | None = None,
        keyword: str | None = None,
    ) -> bool:
        """Stop the current voice interaction and optionally resume capture."""
        target_state = State.COLLECTING if resume_collecting else State.IDLE_LISTEN
        transcriber_cancel = getattr(getattr(self, "transcriber", None), "cancel", None)
        if callable(transcriber_cancel):
            transcriber_cancel()
        self._request_heartbeat_cancel(reason="preempted")
        interrupted = False
        playback_snapshot = None

        if self.user_activity_prompt_active:
            logger.info("Interrupting user activity prompt.")
            if self.async_loop and self.user_activity_interrupt_signal:
                self.async_loop.call_soon_threadsafe(self.user_activity_interrupt_signal.set)
            self.audio_player.interrupt()
            interrupted = True

        # Keep the Turn, audio generation and backend cancel ordered against
        # registration of the next request.
        with self.request_lock:
            current_state = self.sm.current_state
            if current_state in (State.SENDING, State.SPEAKING) or self._has_active_request():
                logger.info("Interrupting current task.")
                self._flush_pending_cancel_metrics()
                self.pipeline_runtime.mark("cancel_requested_at")
                self.pipeline_runtime.cancel_active(f"interrupt:{(source or 'user').lower()}")
                cancelled_turn_id = self.pipeline_runtime.last_cancelled_turn_id
                if self.async_loop and self.interrupt_signal:
                    self.async_loop.call_soon_threadsafe(self.interrupt_signal.set)
                playback_snapshot = self.audio_player.interrupt()
                with self._cancel_metrics_lock:
                    self._pending_cancel_trace_id = cancelled_turn_id
                software_silent_at = getattr(self.audio_player, "software_silent_at", None)
                if cancelled_turn_id and (
                    isinstance(software_silent_at, (int, float))
                    or (not getattr(self, "voice_input_enabled", True) and not self._has_active_request())
                ):
                    self._flush_pending_cancel_metrics()
                current_future = self.state_context["current_llm_future"]
                current_client = self.state_context["current_llm_client"]
                if current_client is None and current_state in (State.SENDING, State.SPEAKING):
                    current_client = self.llm_client
                if current_future:
                    current_future.cancel()
                self.state_context["current_llm_future"] = None
                self.state_context["current_llm_client"] = None
                self.state_context["current_request_generation"] = None
                self._active_request_started_at = 0.0
                self._active_request_first_token_received = False

                if current_client:
                    request_cancel = getattr(type(current_client), "request_cancel", None)
                    if callable(request_cancel):
                        request_cancel(current_client)
                    elif self.async_loop:
                        self._submit_coroutine(current_client.cancel())

                interrupted = True
            elif current_state in (State.COLLECTING, State.HOT_LISTEN):
                logger.info(f"Stopping voice interaction from state {current_state.name}.")
                interrupted = True

        if not interrupted:
            log_event(
                logger,
                logging.DEBUG,
                "interrupt.ignored",
                state=current_state.name,
            )
            return False

        self._invalidate_voice_execution(reason=f"interrupt:{current_state.name.lower()}")

        if source == "wake_word" and keyword and current_state in (State.SENDING, State.SPEAKING):
            self._store_pending_interrupt_context(
                keyword=keyword,
                interrupted_state=current_state,
                playback_snapshot=playback_snapshot,
            )

        self.chunker.reset()
        with self.component_lock:
            self._reset_audio_pipeline_locked(clear_pre_roll=True)

        if target_state == State.COLLECTING:
            self._mark_collecting_started()
        else:
            self._collecting_started_at = 0.0
            self._speech_started_at = 0.0

        self._update_state(target_state)
        return True

    def _drain_audio_status_events(self) -> None:
        capture_drain = getattr(self.capture, "drain_status_events", None)
        capture_events = capture_drain() if callable(capture_drain) else []
        if isinstance(capture_events, list):
            for event_type, payload in capture_events:
                if event_type == "portaudio":
                    logger.warning(f"Audio input status: {payload}")
                elif event_type == "queue_overflow" and isinstance(payload, dict):
                    log_event(
                        logger,
                        logging.WARNING,
                        "audio_input.queue_overflow",
                        **payload,
                    )

        player_drain = getattr(self.audio_player, "drain_status_events", None)
        player_events = player_drain() if callable(player_drain) else []
        if isinstance(player_events, list):
            for status in player_events:
                logger.warning(f"Audio output status: {status}")
        playback_started_at = getattr(
            self.audio_player,
            "first_nonzero_pcm_at",
            None,
        )
        if isinstance(playback_started_at, (int, float)):
            self.pipeline_runtime.mark(
                "playback_started_at",
                timestamp=playback_started_at,
            )
        software_silent_at = getattr(
            self.audio_player,
            "software_silent_at",
            None,
        )
        if (
            self._pending_cancel_trace_id
            and isinstance(software_silent_at, (int, float))
        ):
            self._flush_pending_cancel_metrics()

    def _perception_loop(self):
        audio_queue = self.capture.get_audio_queue()
        last_result_audio = None
        last_result_time = 0.0

        while self.running:
            try:
                chunk = audio_queue.get(timeout=0.1)
            except queue.Empty:
                self._drain_audio_status_events()
                if self._handle_pending_endpoint():
                    continue
                if self._handle_collecting_timeout():
                    continue
                if self.sm.check_hot_listen_timeout():
                    log_event(
                        logger,
                        logging.INFO,
                        "state.hot_listen_timeout",
                        timeout_seconds=self.sm.hot_listen_timeout,
                    )
                    self._update_state(State.IDLE_LISTEN)
                continue

            try:
                self._drain_audio_status_events()
                if self.voice_paused or (self.audio_player.is_playing is True and not getattr(self, 'output_muted', False)):
                    continue
                if self._audio_input_guard_active():
                    continue
                if self._handle_pending_endpoint():
                    continue
                if self._handle_collecting_timeout():
                    continue
                mark_audio_presence = False
                with self.component_lock:
                    event_generation = self._audio_pipeline_generation
                    speech_event = self.vad.process_chunk(chunk)
                    if speech_event:
                        if 'start' in speech_event:
                            self.is_vad_speaking = True
                            mark_audio_presence = True
                        elif 'end' in speech_event:
                            self.is_vad_speaking = False
                if (
                    mark_audio_presence
                    and self._bool_config_value(
                        config.get(
                            "presence_detection",
                            "audio_triggers_presence",
                            default=True,
                        ),
                        default=True,
                    )
                ):
                    self.presence_tracker.mark_present("audio")

                if self.sm.check_hot_listen_timeout():
                    log_event(
                        logger,
                        logging.INFO,
                        "state.hot_listen_timeout",
                        timeout_seconds=self.sm.hot_listen_timeout,
                    )
                    self._update_state(State.IDLE_LISTEN)

                triggered_keyword = self.wake_word.detect(chunk, config.get("audio", "input_sample_rate"))

                if self.sm.current_state in [State.SENDING, State.SPEAKING]:
                    if triggered_keyword:
                        suppress_interrupt, request_age = self._should_suppress_wake_word_interrupt()
                        if suppress_interrupt:
                            log_event(
                                logger,
                                logging.DEBUG,
                                "wake_word.interrupt_suppressed",
                                keyword=triggered_keyword,
                                state=self.sm.current_state.name,
                                reason="sending_grace",
                                request_age_seconds=f"{request_age:.3f}",
                            )
                            self._consume_sentence_chunk(chunk, speech_event, event_generation)
                            continue
                        log_event(
                            logger,
                            logging.INFO,
                            "wake_word.interrupt_requested",
                            keyword=triggered_keyword,
                            state=self.sm.current_state.name,
                        )
                        self.interrupt(
                            resume_collecting=True,
                            source="wake_word",
                            keyword=triggered_keyword,
                        )
                        with self.component_lock:
                            event_generation = self._audio_pipeline_generation
                            speech_event = self.vad.process_chunk(chunk)
                            if speech_event and 'start' in speech_event:
                                self.is_vad_speaking = True
                            elif speech_event and 'end' in speech_event:
                                self.is_vad_speaking = False
                            self.sentence_builder.add_chunk(chunk, speech_event)
                        if speech_event and 'start' in speech_event:
                            self._mark_speech_started(event_generation)
                        continue

                if self.sm.current_state == State.IDLE_LISTEN:
                    accepted, result_audio = self._consume_sentence_chunk(
                        chunk,
                        speech_event,
                        event_generation,
                        max_buffer_samples=self._idle_listen_max_buffer_samples(),
                    )
                    if not accepted:
                        continue
                    if result_audio is not None:
                        last_result_audio = result_audio
                        last_result_time = time.time()

                    if triggered_keyword:
                        reused_buffered_audio = bool(
                            (not self.is_vad_speaking)
                            and last_result_audio is not None
                            and (time.time() - last_result_time) < 1.0
                        )
                        log_event(
                            logger,
                            logging.INFO,
                            "wake_word.detected",
                            keyword=triggered_keyword,
                            reused_buffered_audio=reused_buffered_audio,
                        )
                        if not self.is_vad_speaking and last_result_audio is not None and (time.time() - last_result_time) < 1.0:
                            if not self._audio_generation_is_current(event_generation):
                                continue
                            self._mark_collecting_started(speech_already_started=True)
                            self._update_state(State.COLLECTING)
                            if self._queue_pending_endpoint(last_result_audio, event_generation):
                                self._handle_pending_endpoint()
                        else:
                            self._mark_collecting_started(speech_already_started=self.is_vad_speaking)
                            self._update_state(State.COLLECTING)
                    elif result_audio is not None:
                        # Drop idle speech that did not include a wake word to bound buffer growth.
                        with self.component_lock:
                            self.sentence_builder.reset()
                        log_event(
                            logger,
                            logging.DEBUG,
                            "idle_listen.speech_ignored",
                            reason=(
                                "wake_word_unavailable"
                                if getattr(self.wake_word, "unavailable_reason", None)
                                else "no_wake_word"
                            ),
                            audio_samples=len(result_audio),
                        )
                        last_result_audio = None
                        last_result_time = 0.0

                elif self.sm.current_state == State.HOT_LISTEN:
                    accepted, _ = self._consume_sentence_chunk(
                        chunk,
                        speech_event,
                        event_generation,
                    )
                    if not accepted:
                        continue
                    if self.is_vad_speaking and self.sm.get_hot_listen_elapsed() > 0.8:
                        log_event(
                            logger,
                            logging.INFO,
                            "hot_listen.speech_detected",
                            elapsed_seconds=self.sm.get_hot_listen_elapsed(),
                        )
                        self._mark_collecting_started(speech_already_started=True)
                        self._update_state(State.COLLECTING)

                elif self.sm.current_state == State.COLLECTING:
                    accepted, result_audio = self._consume_sentence_chunk(
                        chunk,
                        speech_event,
                        event_generation,
                    )
                    if not accepted:
                        continue
                    if speech_event and 'start' in speech_event:
                        self._mark_speech_started(event_generation)
                        self._resume_pending_endpoint(event_generation)
                    if result_audio is not None:
                        if self._queue_pending_endpoint(result_audio, event_generation):
                            self._handle_pending_endpoint()
                        continue

                    if self._handle_fallback_silence(chunk, event_generation):
                        continue

                    if self._handle_collecting_timeout():
                        continue
            except Exception:
                logger.exception("語音感知迴圈發生未預期錯誤。")
                continue

    def _begin_voice_pipeline_turn(self, utterance_id: str):
        with self.request_lock:
            if self._shutdown_started or self._backend_switch_in_progress:
                return None
            start_result = self.pipeline_runtime.begin_turn(
                TurnSource.VOICE,
                request_id=utterance_id,
                config_snapshot=self._pipeline_config_snapshot(),
            )
            if not start_result.decision.accepted or start_result.lease is None:
                log_event(
                    logger,
                    logging.WARNING,
                    "voice.turn_rejected",
                    utterance_id=utterance_id,
                    reason=start_result.decision.reason,
                )
                return None
            lease = start_result.lease
            response_generation = int(lease.context.response_generation)
            self._request_generation = max(
                self._request_generation,
                response_generation,
            )
            self.audio_player.set_response_generation(response_generation)
            return lease

    def _start_execution_thread(
        self,
        audio_data,
        *,
        timing: VoiceTurnTiming | None = None,
    ):
        generation = self._next_voice_execution_generation()
        utterance_id = self._build_utterance_id()
        pipeline_lease = self._begin_voice_pipeline_turn(utterance_id)
        if pipeline_lease is None:
            self._update_state(State.IDLE_LISTEN)
            return
        log_event(
            logger,
            logging.DEBUG,
            "voice.execution_thread_started",
            samples=len(audio_data),
            generation=generation,
        )
        exec_thread = threading.Thread(
            target=self._execution_func,
            args=(audio_data, generation, utterance_id, pipeline_lease, timing),
            daemon=True
        )
        exec_thread.start()

    def _execution_func(
        self,
        audio_data,
        execution_generation: int | None = None,
        utterance_id: str | None = None,
        pipeline_lease=None,
        timing: VoiceTurnTiming | None = None,
    ):
        if execution_generation is None:
            execution_generation = self._current_voice_execution_generation()
        utterance_id = utterance_id or self._build_utterance_id()
        if pipeline_lease is None:
            pipeline_lease = self._begin_voice_pipeline_turn(utterance_id)
            if pipeline_lease is None:
                self._update_state(State.IDLE_LISTEN)
                return
        pipeline_turn_id = (
            pipeline_lease.context.turn_id
            if pipeline_lease is not None
            else None
        )
        sample_rate = config.get("audio", "input_sample_rate") or 16000
        duration_seconds = (len(audio_data) / float(sample_rate)) if len(audio_data) else 0.0
        log_event(
            logger,
            logging.DEBUG,
            "voice.utterance_started",
            utterance_id=utterance_id,
            samples=len(audio_data),
            duration_seconds=duration_seconds,
            generation=execution_generation,
        )

        archive_record = None
        if self.whisper_audio_archive is not None:
            try:
                archive_record = self.whisper_audio_archive.save(
                    audio_data,
                    utterance_id=utterance_id,
                )
            except Exception as e:
                logger.warning(
                    f"Failed to archive Whisper input audio, utterance_id={utterance_id}: {e}"
                )

        speaker_future = None
        parallel_speaker_skipped = False
        if (
            self.runtime_selection.settings.parallel_speaker
            and self.speaker_recognizer is not None
            and self.sm.current_state == State.SENDING
        ):
            speaker_future = self._start_parallel_speaker_recognition(
                audio_data,
                utterance_id,
            )
            parallel_speaker_skipped = speaker_future is None

        log_event(
            logger,
            logging.DEBUG,
            "whisper.started",
            utterance_id=utterance_id,
        )
        stt_started_at = time.monotonic()
        if pipeline_turn_id is not None:
            if timing is not None and timing.speech_ended_at is not None:
                self.pipeline_runtime.mark_turn(
                    pipeline_turn_id,
                    "speech_ended_at",
                    timestamp=timing.speech_ended_at,
                )
            if timing is not None:
                self.pipeline_runtime.mark_turn(
                    pipeline_turn_id,
                    "endpoint_committed_at",
                    timestamp=timing.endpoint_committed_at,
                )
            self.pipeline_runtime.mark_turn(
                pipeline_turn_id,
                "stt_started_at",
                timestamp=stt_started_at,
            )
        text = self.transcriber.transcribe(audio_data)
        diagnostics = getattr(self.transcriber, "last_diagnostics", None)
        if isinstance(diagnostics, dict) and diagnostics.get("status") == "error":
            log_event(logger, logging.WARNING, "stt.failed",
                reason=diagnostics.get("reason"), attempts=diagnostics.get("attempts"))
            self.on_message("system", diagnostics.get('message') or "語音辨識失敗或結果異常，請重試或調整辨識服務。")
        stt_completed_at = time.monotonic()
        if pipeline_turn_id is not None:
            self.pipeline_runtime.mark_turn(
                pipeline_turn_id,
                "stt_completed_at",
                timestamp=stt_completed_at,
            )
        log_event(
            logger,
            logging.INFO,
            "whisper.completed",
            utterance_id=utterance_id,
            transcript_chars=len(text),
            transcript_empty=not bool(text),
        )
        if text:
            log_event(
                logger,
                logging.DEBUG,
                "whisper.transcript",
                utterance_id=utterance_id,
                transcript=text,
            )

        if not self._should_continue_voice_execution(
            execution_generation,
            utterance_id=utterance_id,
            stage="after_whisper",
        ):
            self._cancel_speaker_future(
                speaker_future,
                reason="stale_after_stt",
            )
            if archive_record is not None:
                try:
                    self.whisper_audio_archive.write_transcript_sidecar(
                        archive_record,
                        transcript=text,
                        speaker_name=None,
                    )
                except Exception as e:
                    logger.warning(
                        f"Failed to write Whisper archive sidecar, utterance_id={utterance_id}: {e}"
                    )
            if pipeline_turn_id is not None:
                self._complete_pipeline_turn(
                    pipeline_turn_id,
                    outcome="stale_after_stt",
                )
            return

        speaker_name = None
        if speaker_future is not None:
            try:
                speaker_name = speaker_future.result(
                    timeout=max(
                        0.1,
                        float(
                            config.get(
                                "pipeline_v2_5",
                                "speaker_join_timeout_seconds",
                                default=15.0,
                            )
                        ),
                    )
                )
            except FutureTimeoutError:
                self._cancel_speaker_future(
                    speaker_future,
                    reason="join_timeout",
                )
                logger.warning(
                    "Parallel speaker recognition timed out, utterance_id=%s",
                    utterance_id,
                )
            except Exception as e:
                logger.warning(
                    f"Parallel speaker recognition failed, utterance_id={utterance_id}: {e}"
                )
        elif (
            not parallel_speaker_skipped
            and self.speaker_recognizer is not None
            and self.sm.current_state == State.SENDING
        ):
            speaker_name = self._identify_speaker_for_utterance(
                audio_data,
                utterance_id,
            )
        elif self.sm.current_state == State.SENDING:
            logger.debug(
                f"Speaker recognition skipped, utterance_id={utterance_id}, "
                "reason=disabled_or_unavailable"
            )

        if archive_record is not None:
            try:
                self.whisper_audio_archive.write_transcript_sidecar(
                    archive_record,
                    transcript=text,
                    speaker_name=speaker_name,
                )
            except Exception as e:
                logger.warning(
                    f"Failed to write Whisper archive sidecar, utterance_id={utterance_id}: {e}"
                )

        if self._should_continue_voice_execution(
            execution_generation,
            utterance_id=utterance_id,
            stage="before_llm",
        ):
            if text:
                self.on_message("user", text, speaker_name=speaker_name or "未知")
                self._mark_user_interaction()
                if self._should_retry_transcript_locally(text):
                    self._consume_pending_interrupt_notice()
                    log_event(
                        logger,
                        logging.INFO,
                        "llm.request_skipped",
                        mode="voice",
                        request_id=utterance_id,
                        reason="noisy_transcript",
                    )
                    self.on_message("assistant", _NOISY_TRANSCRIPT_RETRY_MESSAGE, update_existing=False)
                    self._submit_coroutine(self._speak_standalone_message_async(
                        _NOISY_TRANSCRIPT_RETRY_MESSAGE,
                        target_state=State.HOT_LISTEN if self._hot_listen_enabled() else State.IDLE_LISTEN,
                        voice_execution_generation=execution_generation,
                    ))
                    if pipeline_turn_id is not None:
                        self._complete_pipeline_turn(
                            pipeline_turn_id,
                            outcome="local_retry",
                        )
                    return

                if self._should_skip_llm_request(mode="voice", request_id=utterance_id):
                    if pipeline_turn_id is not None:
                        self._complete_pipeline_turn(
                            pipeline_turn_id,
                            outcome="circuit_open",
                        )
                    return

                self._clear_interrupt_signal()
                self.audio_player.reset_interrupt()
                self.chunker.reset()

                try:
                    llm_client = self.llm_client
                    interrupt_notice = self._consume_pending_interrupt_notice()
                    llm_text = self._build_llm_text(
                        text,
                        speaker_name,
                        interrupt_notice=interrupt_notice,
                        request_id=utterance_id,
                    )
                    if speaker_name:
                        log_event(
                            logger,
                            logging.DEBUG,
                            "llm.prompt_enriched",
                            utterance_id=utterance_id,
                            speaker=speaker_name,
                        )
                    if interrupt_notice:
                        log_event(
                            logger,
                            logging.DEBUG,
                            "llm.interrupt_notice_applied",
                            utterance_id=utterance_id,
                        )
                    self._submit_request(
                        self._execute_llm_request(
                            llm_text,
                            llm_client=llm_client,
                            request_id=utterance_id,
                            speaker_name=speaker_name,
                        ),
                        llm_client,
                        source=TurnSource.VOICE,
                        request_id=utterance_id,
                        pipeline_lease=pipeline_lease,
                    )
                except Exception as e:
                    logger.error(f"無法啟動 LLM 請求：{e}")
                    self._clear_request()
                    self._update_state(State.IDLE_LISTEN)
                    if pipeline_turn_id is not None:
                        self._complete_pipeline_turn(
                            pipeline_turn_id,
                            outcome="submit_failed",
                        )
            else:
                self._consume_pending_interrupt_notice()
                log_event(
                    logger,
                    logging.INFO,
                    "whisper.empty_transcript",
                    utterance_id=utterance_id,
                    duration_seconds=duration_seconds,
                )
                self._update_state(State.HOT_LISTEN if self._hot_listen_enabled() else State.IDLE_LISTEN)
                if pipeline_turn_id is not None:
                    self._complete_pipeline_turn(
                        pipeline_turn_id,
                        outcome="empty_transcript",
                    )
        elif pipeline_turn_id is not None:
            self._complete_pipeline_turn(
                pipeline_turn_id,
                outcome="stale_before_llm",
            )

    def _start_parallel_speaker_recognition(self, audio_data, utterance_id: str):
        """Start one daemon speaker task, or skip while a prior task is still running."""
        with self._speaker_task_lock:
            if self._speaker_tasks_closed:
                return None
            active_future = self._speaker_active_future
            if active_future is not None and not active_future.done():
                log_event(
                    logger,
                    logging.WARNING,
                    "speaker_recognition.skipped",
                    utterance_id=utterance_id,
                    reason="previous_task_in_flight",
                )
                return None
            future = Future()
            self._speaker_active_future = future

        def run_speaker_task():
            try:
                if not future.set_running_or_notify_cancel():
                    return
                result = self._identify_speaker_for_utterance(
                    audio_data,
                    utterance_id,
                    parallel=True,
                )
            except BaseException as exc:
                if not future.done():
                    future.set_exception(exc)
            else:
                if not future.done():
                    future.set_result(result)
            finally:
                with self._speaker_task_lock:
                    if self._speaker_active_future is future:
                        self._speaker_active_future = None

        worker = threading.Thread(
            target=run_speaker_task,
            name=f"speaker-recognition-{utterance_id[-8:]}",
            daemon=True,
        )
        try:
            worker.start()
        except Exception as exc:
            with self._speaker_task_lock:
                if self._speaker_active_future is future:
                    self._speaker_active_future = None
            if not future.done():
                future.set_exception(exc)
        return future

    @staticmethod
    def _cancel_speaker_future(future, *, reason: str) -> bool:
        if future is None or future.done():
            return False
        cancelled = future.cancel()
        log_event(
            logger,
            logging.DEBUG,
            "speaker_recognition.cancel_requested",
            reason=reason,
            cancelled_before_start=cancelled,
            running=future.running(),
        )
        return cancelled

    def _identify_speaker_for_utterance(
        self,
        audio_data,
        utterance_id: str,
        *,
        parallel: bool = False,
    ):
        log_event(
            logger,
            logging.DEBUG,
            "speaker_recognition.started",
            utterance_id=utterance_id,
            parallel=parallel,
        )
        try:
            speaker_name = self.speaker_recognizer.identify(
                audio_data,
                utterance_id=utterance_id,
            )
        except Exception as exc:
            logger.warning(
                f"Speaker recognition failed, utterance_id={utterance_id}: {exc}"
            )
            return None
        if speaker_name:
            log_event(
                logger,
                logging.INFO,
                "speaker_recognition.matched",
                utterance_id=utterance_id,
                speaker=speaker_name,
            )
        return speaker_name

    async def _execute_llm_request(
        self,
        text,
        llm_client=None,
        request_id: str | None = None,
        speaker_name: str | None = None,
        *,
        input_mode: str = "voice",
    ):
        llm_client = llm_client or self.llm_client
        self.pipeline_runtime.mark("llm_started_at")
        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M（%A）")
        prompt_with_hint = self._build_llm_prompt(text, current_time=current_time)
        log_llm_io(
            "llm_input",
            prompt_with_hint,
            actor=speaker_name or "使用者",
            mode=input_mode,
            request_id=request_id,
            speaker=speaker_name,
        )

        sentence_queue = asyncio.Queue(
            maxsize=self.runtime_selection.settings.tts_queue_chunks
        )
        worker_task = asyncio.create_task(self._tts_worker(sentence_queue))

        full_response = ""
        pending_response_whitespace = ""
        completed_normally = False
        first_token_received = False
        stream_activity_count = 0
        last_stream_activity_at = 0.0
        allow_hot_listen = False
        interrupted = False
        failure_reason = None
        should_refresh_session = False
        timeout_notice = None
        empty_response_notice = None
        backend_error_notice = None
        gen = None
        llm_stream_active = False
        request_started_at = time.monotonic()
        last_content_at = request_started_at
        progress = _TurnProgress(self, speak=True)
        try:
            # Text requests already record their start in send_text_message;
            # speech output must not change the input mode or count a second turn.
            if input_mode != "text":
                log_event(logger, logging.INFO, "llm.request_started", mode=input_mode, request_id=request_id)
            first_token_received = False
            llm_stream_active = True
            gen = self._open_chat_stream(llm_client, prompt_with_hint)

            while True:
                if not self._is_current_request_context():
                    interrupted = True
                    break
                timeout_stage, timeout = self._next_llm_stream_timeout(
                    first_token_received,
                    request_started_at=request_started_at,
                    last_content_at=last_content_at,
                    backend_progress_at=getattr(llm_client, "last_backend_progress_at", None),
                )
                try:
                    chunk = await asyncio.wait_for(gen.__anext__(), timeout=timeout)
                except StopAsyncIteration:
                    completed_normally = True
                    break
                except asyncio.TimeoutError:
                    progress.stop_audio()
                    if self._is_current_request_context():
                        await llm_client.cancel()
                    failure_reason = f"timeout:{timeout_stage}"
                    should_refresh_session = True
                    log_event(
                        logger,
                        logging.ERROR,
                        "llm.timeout",
                        mode=input_mode,
                        request_id=request_id,
                        stage=timeout_stage,
                        timeout_seconds=timeout,
                        response_chars=len(full_response),
                        stream_activity_count=stream_activity_count,
                        seconds_since_stream_activity=(
                            f"{time.monotonic() - last_stream_activity_at:.3f}"
                            if last_stream_activity_at
                            else None
                        ),
                    )
                    timeout_notice = (
                        _LLM_PARTIAL_RESPONSE_TIMEOUT_MESSAGE
                        if full_response
                        else _LLM_TIMEOUT_MESSAGE
                    )
                    break

                if isinstance(chunk, AgentProgress):
                    progress.update(chunk)
                    continue

                if self._is_stream_activity_keepalive(chunk):
                    stream_activity_count += 1
                    last_stream_activity_at = time.monotonic()
                    if not first_token_received and (
                        stream_activity_count == 1 or stream_activity_count % 25 == 0
                    ):
                        log_event(
                            logger,
                            logging.DEBUG,
                            "llm.stream_activity_before_first_token",
                            mode=input_mode,
                            request_id=request_id,
                            stream_activity_count=stream_activity_count,
                        )
                    if (
                        not self._is_current_request_context()
                        or self.sm.current_state not in (State.SENDING, State.SPEAKING)
                        or self.interrupt_signal.is_set()
                    ):
                        interrupted = True
                        if self._is_current_request_context():
                            await llm_client.cancel()
                        break
                    continue

                last_content_at = time.monotonic()

                processed_output = self.llm_output_processor.process(chunk)
                if not processed_output.speakable:
                    continue
                chunk = processed_output.text

                chunk, pending_response_whitespace = self._normalize_response_chunk(
                    full_response,
                    pending_response_whitespace,
                    chunk,
                )
                if not chunk:
                    continue

                if not first_token_received:
                    progress.stop_audio()
                    first_token_received = True
                    self._mark_active_request_first_token_received()
                    self.pipeline_runtime.mark("llm_first_token_at")
                    log_event(logger, logging.DEBUG, "llm.first_token_received", mode=input_mode, request_id=request_id)

                if (
                    not self._is_current_request_context()
                    or self.sm.current_state not in (State.SENDING, State.SPEAKING)
                    or self.interrupt_signal.is_set()
                ):
                    interrupted = True
                    if self._is_current_request_context():
                        await llm_client.cancel()
                    break

                candidate_response = full_response + chunk
                backend_error_reason = self._classify_backend_error_response(candidate_response)
                if backend_error_reason:
                    full_response = candidate_response
                    failure_reason = f"backend_error_output:{backend_error_reason}"
                    should_refresh_session = True
                    backend_error_notice = _LLM_BACKEND_ERROR_MESSAGE
                    log_event(
                        logger,
                        logging.ERROR,
                        "llm.backend_error_output",
                        mode=input_mode,
                        request_id=request_id,
                        reason=backend_error_reason,
                        response_head=full_response[:200],
                    )
                    break

                full_response += chunk
                self.on_message("assistant", full_response)
                if hasattr(self.chunker, "set_queue_pressure"):
                    maxsize = getattr(sentence_queue, "maxsize", 0)
                    pressure = (
                        sentence_queue.qsize() / maxsize
                        if maxsize and maxsize > 0
                        else 0.0
                    )
                    self.chunker.set_queue_pressure(pressure)
                for sentence in self.chunker.add_token(chunk):
                    if self.interrupt_signal.is_set() or not self._is_current_request_context():
                        break
                    if self.sm.current_state == State.SENDING:
                        log_event(logger, logging.DEBUG, "llm.first_sentence_ready", mode=input_mode, request_id=request_id)
                        self._update_state(State.SPEAKING)
                    await sentence_queue.put(sentence)

            progress.stop_audio()
            llm_stream_active = False

            if (
                completed_normally
                and not full_response
                and (
                    not self._is_current_request_context()
                    or self.sm.current_state not in (State.SENDING, State.SPEAKING)
                    or self.interrupt_signal.is_set()
                )
            ):
                interrupted = True

            if completed_normally and full_response and not failure_reason:
                log_event(
                    logger,
                    logging.INFO,
                    "llm.completed",
                    mode=input_mode,
                    request_id=request_id,
                    response_chars=len(full_response),
                    completion_reason="completed",
                )
            elif completed_normally and not interrupted and not failure_reason:
                failure_reason = "empty_response"
                should_refresh_session = True
                empty_response_notice = _LLM_EMPTY_RESPONSE_MESSAGE
                self.on_message("assistant", _LLM_EMPTY_RESPONSE_MESSAGE, update_existing=False)

            if (
                self._is_current_request_context()
                and self.sm.current_state in [State.SENDING, State.SPEAKING]
                and not self.interrupt_signal.is_set()
            ):
                flushed_sentences = list(self.chunker.flush())
                if (
                    flushed_sentences
                    or timeout_notice
                    or empty_response_notice
                    or backend_error_notice
                ) and self.sm.current_state == State.SENDING:
                    log_event(logger, logging.DEBUG, "llm.flush_promoted_to_speaking", mode=input_mode, request_id=request_id)
                    self._update_state(State.SPEAKING)
                for sentence in flushed_sentences:
                    await sentence_queue.put(sentence)
                if timeout_notice:
                    await sentence_queue.put(timeout_notice)
                    if full_response:
                        self.on_message("assistant", full_response + "\n\n" + timeout_notice)
                    else:
                        self.on_message("assistant", timeout_notice, update_existing=False)
                elif empty_response_notice:
                    await sentence_queue.put(empty_response_notice)
                elif backend_error_notice:
                    await sentence_queue.put(backend_error_notice)
                    self.on_message("assistant", backend_error_notice, update_existing=False)
                elif full_response and not failure_reason:
                    self.on_message("assistant", full_response)

            await sentence_queue.put(None)
            await worker_task

            while (
                self.audio_player.is_playing
                and not self.interrupt_signal.is_set()
                and self._is_current_request_context()
            ):
                self._drain_audio_status_events()
                await asyncio.sleep(0.1)
            if self._is_current_request_context():
                self._drain_audio_status_events()
            if completed_normally and full_response and not interrupted and not failure_reason:
                self._mark_session_activity()
                self._mark_delivered_reports_for_request(
                    request_id,
                    delivered_by=speaker_name,
                    response_text=full_response,
                )
            allow_hot_listen = (
                self._hot_listen_enabled()
                and not self.interrupt_signal.is_set()
                and self._is_current_request_context()
            )

        except asyncio.CancelledError:
            interrupted = True
            progress.stop_audio()
            worker_task.cancel()
            if llm_stream_active and self._is_current_request_context():
                try:
                    await llm_client.cancel()
                except Exception:
                    logger.debug("Failed to cancel LLM request after task cancellation.", exc_info=True)
            raise
        except Exception as exc:
            progress.stop_audio()
            if not self._is_current_request_context():
                interrupted = True
                worker_task.cancel()
                return
            failure_reason = f"exception:{type(exc).__name__}"
            should_refresh_session = True
            logger.exception("LLM/TTS 錯誤。")
            error_msg = (
                _LLM_BACKEND_ERROR_MESSAGE
                if isinstance(exc, LLMBackendUnavailableError)
                else "抱歉，系統運作發生錯誤，請稍後再試。"
            )
            if not worker_task.done():
                if self.sm.current_state == State.SENDING:
                    self._update_state(State.SPEAKING)
                await sentence_queue.put(error_msg)
                await sentence_queue.put(None)
                await worker_task
                while (
                    self.audio_player.is_playing
                    and not self.interrupt_signal.is_set()
                    and self._is_current_request_context()
                ):
                    self._drain_audio_status_events()
                    await asyncio.sleep(0.1)

            if full_response:
                self.on_message("assistant", full_response + "\n\n" + error_msg)
            else:
                self.on_message("assistant", error_msg, update_existing=False)
            if self._is_current_request_context():
                self._update_state(State.IDLE_LISTEN)
        finally:
            await progress.close(interrupted=interrupted or not self._is_current_request_context())
            if gen is not None:
                try:
                    await gen.aclose()
                except Exception:
                    logger.debug("Failed to close voice LLM generator.", exc_info=True)
            response_status = (
                "interrupted"
                if interrupted
                else failure_reason or ("completed" if completed_normally else "cancelled")
            )
            log_llm_io(
                "llm_output",
                full_response,
                actor="LLM",
                mode=input_mode,
                request_id=request_id,
                status=response_status,
            )
            if interrupted:
                log_event(logger, logging.INFO, "llm.request_interrupted", mode=input_mode, request_id=request_id)
            elif failure_reason:
                self._record_llm_failure(mode=input_mode, reason=failure_reason, request_id=request_id)
                if should_refresh_session:
                    try:
                        await self._refresh_session_async()
                    except Exception:
                        logger.exception("Failed to refresh LLM session after voice request failure.")
            elif completed_normally and full_response and not failure_reason:
                self._record_llm_success()
            if interrupted or failure_reason or not (completed_normally and full_response):
                self._clear_report_delivery_for_request(request_id)
            if self._is_current_request_context():
                self._drain_audio_status_events()
                if allow_hot_listen and self.sm.current_state == State.SPEAKING:
                    self._update_state(State.HOT_LISTEN)
                elif self.sm.current_state in (State.SENDING, State.SPEAKING):
                    self._update_state(State.IDLE_LISTEN)
            elif not getattr(self, "voice_input_enabled", True):
                player_drain = getattr(self.audio_player, "drain_status_events", None)
                player_events = player_drain() if callable(player_drain) else []
                if isinstance(player_events, list):
                    for status in player_events:
                        logger.warning(f"Audio output status: {status}")

            turn_id = _REQUEST_CONTEXT_TURN_ID.get()
            if turn_id is not None:
                if failure_reason:
                    self._complete_pipeline_turn(turn_id, outcome=failure_reason)
                elif interrupted:
                    self._complete_pipeline_turn(turn_id, outcome="interrupted")

            if not worker_task.done():
                worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.debug("Failed while draining TTS worker.", exc_info=True)

    async def _tts_worker(self, q: asyncio.Queue):
        failure_notified = False
        response_generation = _REQUEST_CONTEXT_GENERATION.get()
        turn_id = _REQUEST_CONTEXT_TURN_ID.get()
        first_chunk_seen = False
        while True:
            try:
                sentence = await q.get()
            except asyncio.CancelledError:
                raise

            try:
                if sentence is None:
                    break
                if not self.interrupt_signal.is_set() and not getattr(self, 'output_muted', False):
                    speech_signal = _OutputInterruptSignal(
                        self,
                        self.interrupt_signal,
                        request_generation=response_generation,
                    )
                    if hasattr(
                        self.tts_engine,
                        "synthesize_stream",
                    ):
                        self.pipeline_runtime.mark("tts_started_at")
                        played = False
                        audio_stream = self.tts_engine.synthesize_stream(
                            sentence,
                            speech_signal,
                            response_generation=response_generation,
                            turn_id=turn_id,
                        )
                        try:
                            async for audio_chunk in audio_stream:
                                if (
                                    speech_signal.is_set()
                                    or not self._is_current_request_context()
                                ):
                                    break
                                if not first_chunk_seen:
                                    first_chunk_seen = True
                                    self.pipeline_runtime.mark("tts_first_chunk_at")
                                accepted = await asyncio.to_thread(
                                    self.audio_player.play,
                                    audio_chunk,
                                    response_generation=response_generation,
                                )
                                played = accepted or played
                        finally:
                            stream_close = getattr(audio_stream, "aclose", None)
                            if callable(stream_close):
                                await stream_close()
                        result = None
                        tts_diagnostics = getattr(self.tts_engine, "last_diagnostics", None)
                        if isinstance(tts_diagnostics, dict) and tts_diagnostics.get("status") == "error" and not failure_notified:
                            failure_notified = True
                            self.on_message("system", "Gemini 語音產生失敗或中斷，請查看文字回覆或調整語音設定。")
                        if not played and not speech_signal.is_set():
                            log_event(
                                logger,
                                logging.WARNING,
                                "tts.playback_failed",
                                backend=config.get("tts", "backend", default="edge"),
                                reason="empty_or_rejected_audio",
                            )
                            if not failure_notified:
                                failure_notified = True
                                self.on_message(
                                    "system",
                                    "語音播放失敗，請檢查 TTS backend 或網路連線。",
                                )
                    else:
                        result = await self._speak_output(
                            sentence,
                            self.audio_player,
                            self.interrupt_signal,
                        )
                    reason = getattr(result, "reason", None)
                    if (
                        result is not None
                        and getattr(result, "played", True) is False
                        and reason not in {"empty_text", "interrupted"}
                    ):
                        log_event(
                            logger,
                            logging.WARNING,
                            "tts.playback_failed",
                            backend=getattr(result, "backend", None),
                            reason=reason,
                            error_type=getattr(result, "error_type", None),
                        )
                        if not failure_notified:
                            failure_notified = True
                            self.on_message("system", "語音播放失敗，請檢查 TTS backend 或網路連線。")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("TTS Worker 錯誤。")
            finally:
                q.task_done()

    def change_backend(self, backend_name):
        """Switch the active LLM backend."""
        try:
            backend_name = self.backend_catalog.llm.resolve(backend_name).canonical_id
        except KeyError as exc:
            self.last_backend_switch_error = str(exc)
            logger.warning("拒絕未知的 LLM 後端：%s", backend_name)
            return False
        self.last_backend_switch_error = ""
        if not self._try_begin_backend_switch():
            logger.warning(f"略過後端切換，系統忙碌中：{backend_name}")
            self.last_backend_switch_error = "系統忙碌中，請等目前回覆完成後再切換 LLM 後端。"
            return False

        new_client = None
        try:
            backend_config = config.get("llm", backend_name, default={}) or {}
            new_client = create_llm_client(backend_name, **backend_config)
            with self.request_lock:
                shutting_down = self._shutdown_started
                if not shutting_down:
                    self._backend_switch_candidate = new_client
            if shutting_down:
                self.last_backend_switch_error = "系統正在關閉，已取消 LLM 後端切換。"
                self._close_llm_client(new_client)
                return False

            try:
                self._ensure_llm_client_ready_blocking(new_client)
            except Exception as exc:
                self.last_backend_switch_error = str(exc)
                log_event(
                    logger,
                    logging.WARNING,
                    "llm.backend_switch_ready_failed",
                    backend=backend_name,
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
                self._close_llm_client(new_client)
                return False

            config_error = None
            with self.request_lock:
                can_commit = (
                    not self._shutdown_started
                    and self._backend_switch_candidate is new_client
                    and not self._has_active_request()
                    and not self.is_busy()
                    and not self._heartbeat_active
                    and not self._session_refresh_in_progress
                )
                if can_commit:
                    old_client = self.llm_client
                    try:
                        config.set("llm", "active_backend", value=backend_name)
                    except Exception as exc:
                        config_error = exc
                    else:
                        self.llm_client = new_client
                        self.pipeline_runtime.advance_backend_instance_generation()
                        self._backend_switch_candidate = None
                else:
                    old_client = None

            if not can_commit:
                self.last_backend_switch_error = "系統狀態已改變，已取消 LLM 後端切換。"
                self._close_llm_client(new_client)
                return False

            if config_error is not None:
                self.last_backend_switch_error = str(config_error)
                self._close_llm_client(new_client)
                return False

            self._close_llm_client(old_client)
            logger.info(f"LLM 後端切換至：{backend_name}")
            return True
        except Exception as exc:
            self.last_backend_switch_error = str(exc)
            if new_client is not None:
                self._close_llm_client(new_client)
            log_event(
                logger,
                logging.WARNING,
                "llm.backend_switch_failed",
                backend=backend_name,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return False
        finally:
            self._finish_backend_switch(new_client)

    def set_voice_enabled(self, enabled: bool):
        """Enable or pause microphone-driven voice input."""
        if enabled and not getattr(self, 'voice_input_enabled', True):
            return False
        previous_state = self.sm.current_state
        was_voice_paused = self.voice_paused
        self.voice_paused = not enabled
        mode = "語音" if enabled else "文字"
        logger.info(f"輸入模式切換至：{mode}模式")

        if enabled:
            if previous_state == State.COLLECTING:
                self._update_state(State.IDLE_LISTEN)
            elif was_voice_paused and previous_state in (State.SENDING, State.SPEAKING):
                self.interrupt()
            return

        if self.user_activity_prompt_active or previous_state != State.IDLE_LISTEN:
            self.interrupt()

    def set_microphone_muted(self, muted: bool):
        """Change the input gate without cancelling an ongoing backend response."""
        if not getattr(self, 'voice_input_enabled', True):
            return False
        self.voice_paused = bool(muted)
        with self.component_lock:
            self._reset_audio_pipeline_locked(clear_pre_roll=True)
        if muted and self.sm.current_state in (State.COLLECTING, State.HOT_LISTEN):
            self._update_state(State.IDLE_LISTEN)
        return True

    def set_output_muted(self, muted: bool):
        if not getattr(self, 'voice_output_enabled', True) and not muted:
            return False
        self.output_muted = bool(muted)
        self._output_mute_epoch = getattr(self, '_output_mute_epoch', 0) + 1
        self.audio_player.set_muted(self.output_muted)
        return True

    async def _speak_output(self, text, player, interrupt_signal, **kwargs):
        if getattr(self, 'output_muted', False):
            return None
        signal = _OutputInterruptSignal(self, interrupt_signal) if hasattr(self, '_output_mute_epoch') else interrupt_signal
        return await self.tts_engine.speak_stream(text, player, signal, **kwargs)

    def on_user_activity(self, source: str) -> bool:
        """Handle global input activity and optionally enter hot listen."""
        if self._bool_config_value(
            config.get(
                "presence_detection",
                "input_triggers_presence",
                default=True,
            ),
            default=True,
        ):
            self.presence_tracker.mark_present(source)
        if self.voice_paused:
            return False
        if not self._hot_listen_enabled():
            return False
        if not self._bool_config_value(
            config.get("user_activity_prompt", "enabled", default=True),
            default=True,
        ):
            return False
        if self.async_loop is None:
            return False
        if self.sm.current_state != State.IDLE_LISTEN:
            return False

        with self.activity_prompt_lock:
            if self.user_activity_prompt_active:
                return False
            if self.sm.current_state != State.IDLE_LISTEN:
                return False
            self.user_activity_prompt_active = True

        prompt_text = config.get(
            "user_activity_prompt",
            "text",
            default="請問有甚麼事嗎？",
        )
        logger.info(f"User activity detected from {source}, prompting hot listen.")
        try:
            self._submit_coroutine(self._speak_prompt_and_enter_hot_listen(prompt_text))
        except Exception:
            with self.activity_prompt_lock:
                self.user_activity_prompt_active = False
            raise
        return True

    def _build_heartbeat_prompt(self) -> str:
        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M（%A）")
        presence_status = self.presence_tracker.get_status_text()
        interval_text = self._format_heartbeat_interval_text(
            self._resolve_heartbeat_interval_seconds()
        )
        sections = [
            self._format_system_hint(f"這是{interval_text}的定期巡檢，不是使用者主動發起的對話"),
            self._format_system_hint(f"目前時間：{current_time}"),
            self._format_system_hint(f"附近偵測狀態：{presence_status}"),
            self._format_system_hint(
                "若附近可能無人，需要留下的提醒仍直接回覆簡短內容，app 會決定僅顯示 UI；"
                "不要因無人而將應顯示的提醒改成 NOP 或 SILENT。"
            ),
            self._format_system_hint(
                "請檢查是否有需要處理的事項。回覆規則："
                f"若無事可做，只回覆「{_HEARTBEAT_NOP_TAG}」。"
                f"若只需靜默紀錄且不需 UI 提醒，回覆「{_HEARTBEAT_SILENT_TAG}」加簡短紀錄。"
                "若需要留下提醒，直接用自然口語回覆內容，請控制在兩三句話以內。"
            ),
        ]
        sections.append(
            self._format_system_hint(
                "Heartbeat checks must be read-only. Do not run shell commands, tests, "
                "or tools that modify files. Use only existing context. Due schedules are "
                "dispatched separately by the app; do not execute or claim them here. "
                f"If existing context has no concrete reminder, reply exactly {_HEARTBEAT_NOP_TAG}."
            )
        )
        return "\n".join(section for section in sections if section)

    @staticmethod
    def _parse_heartbeat_response(response: str) -> tuple[str, str]:
        stripped = (response or "").strip()
        if _HEARTBEAT_NOP_TAG in stripped:
            return "nop", ""
        if _HEARTBEAT_SILENT_TAG in stripped:
            return "silent", ""
        spoken = (
            stripped.replace(_HEARTBEAT_NOP_TAG, "")
            .replace(_HEARTBEAT_SILENT_TAG, "")
            .strip()
        )
        if not spoken:
            return "nop", ""
        if len(spoken) > _HEARTBEAT_SPEAK_MAX_CHARS:
            spoken = spoken[: _HEARTBEAT_SPEAK_MAX_CHARS - 1].rstrip() + "…"
        return "speak", spoken

    async def _wait_for_heartbeat_chunk(self, gen, cancel_event, timeout: float):
        anext_task = asyncio.create_task(gen.__anext__())
        cancel_task = (
            asyncio.create_task(cancel_event.wait())
            if cancel_event is not None
            else None
        )
        tasks = [anext_task]
        if cancel_task is not None:
            tasks.append(cancel_task)

        try:
            done, _ = await asyncio.wait(
                tasks,
                timeout=timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if cancel_task is not None and cancel_task in done:
                anext_task.cancel()
                try:
                    await anext_task
                except (asyncio.CancelledError, StopAsyncIteration):
                    pass
                raise asyncio.CancelledError

            if anext_task in done:
                return anext_task.result()

            anext_task.cancel()
            try:
                await anext_task
            except (asyncio.CancelledError, StopAsyncIteration):
                pass
            raise asyncio.TimeoutError
        finally:
            # Parent-task cancellation must not leave __anext__ running: callers
            # close the generator and release the LLM request after this returns.
            if not anext_task.done():
                anext_task.cancel()
                await asyncio.gather(anext_task, return_exceptions=True)
            if cancel_task is not None and not cancel_task.done():
                cancel_task.cancel()
                try:
                    await cancel_task
                except asyncio.CancelledError:
                    pass

    async def _close_async_generator(self, gen, *, event_name: str, heartbeat_id: str):
        if gen is None:
            return
        try:
            await gen.aclose()
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                event_name,
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )

    async def _on_heartbeat_fire(self):
        heartbeat_id = self._build_utterance_id()
        pipeline_turn_id = None

        if not self.running:
            return
        if not self._heartbeat_enabled():
            return
        if not self._heartbeat_within_active_window():
            if not self._heartbeat_off_hours_logged:
                # Log the first off-hours skip only; later ticks remain quiet.
                log_event(
                    logger,
                    logging.DEBUG,
                    "heartbeat.skipped",
                    heartbeat_id=heartbeat_id,
                    reason="outside_active_hours",
                    active_hours=f"{_HEARTBEAT_ACTIVE_START_HOUR:02d}:00-{_HEARTBEAT_ACTIVE_END_HOUR:02d}:00",
                )
                self._heartbeat_off_hours_logged = True
            return
        # Reset once active hours resume so the next off-hours skip is logged.
        self._heartbeat_off_hours_logged = False
        if self._heartbeat_active:
            return
        if self.sm.current_state != State.IDLE_LISTEN:
            log_event(
                logger,
                logging.DEBUG,
                "heartbeat.skipped",
                heartbeat_id=heartbeat_id,
                reason="not_idle",
                state=self.sm.current_state.name,
            )
            return
        with self.request_lock:
            if (
                self._shutdown_started
                or self._backend_switch_in_progress
                or self._has_active_request()
            ):
                log_event(
                    logger,
                    logging.DEBUG,
                    "heartbeat.skipped",
                    heartbeat_id=heartbeat_id,
                    reason="backend_switch_or_active_request",
                )
                return
        if self.user_activity_prompt_active:
            log_event(
                logger,
                logging.DEBUG,
                "heartbeat.skipped",
                heartbeat_id=heartbeat_id,
                reason="activity_prompt_active",
            )
            return

        is_open, retry_after, _ = self._get_llm_circuit_status()
        if is_open:
            log_event(
                logger,
                logging.DEBUG,
                "heartbeat.skipped",
                heartbeat_id=heartbeat_id,
                reason="circuit_open",
                retry_after_seconds=f"{retry_after:.1f}",
            )
            return

        with self.request_lock:
            if (
                self._shutdown_started
                or self._backend_switch_in_progress
                or self._has_active_request()
                or self._heartbeat_active
                or self.sm.current_state != State.IDLE_LISTEN
            ):
                return
            self._heartbeat_active = True
            self._heartbeat_cancel_event = asyncio.Event()
            self._heartbeat_cancel_reason = None
        start_result = self.pipeline_runtime.begin_turn(
            TurnSource.HEARTBEAT,
            request_id=heartbeat_id,
        )
        if not start_result.decision.accepted or start_result.lease is None:
            with self.request_lock:
                self._heartbeat_active = False
                self._heartbeat_cancel_event = None
                self._heartbeat_cancel_reason = None
            return
        pipeline_turn_id = start_result.lease.context.turn_id
        log_event(
            logger,
            logging.INFO,
            "heartbeat.tick_started",
            heartbeat_id=heartbeat_id,
            scheduled=False,
        )

        outcome = "incomplete"
        try:
            outcome = await self._execute_heartbeat_request(heartbeat_id)
        except asyncio.CancelledError:
            outcome = "cancelled"
            log_event(logger, logging.INFO, "heartbeat.cancelled", heartbeat_id=heartbeat_id)
        except Exception as exc:
            outcome = f"exception:{type(exc).__name__}"
            log_event(
                logger,
                logging.ERROR,
                "heartbeat.failed",
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
        finally:
            if pipeline_turn_id is not None:
                self._complete_pipeline_turn(pipeline_turn_id, outcome=outcome)
            with self.request_lock:
                self._heartbeat_active = False
                self._heartbeat_cancel_event = None
                self._heartbeat_cancel_reason = None
            log_event(logger, logging.INFO, "heartbeat.ended", heartbeat_id=heartbeat_id)

    async def _on_schedule_poll(self):
        if not self.running or not self._schedule_enabled() or self._heartbeat_active:
            return
        if self.sm.current_state != State.IDLE_LISTEN:
            return
        with self.request_lock:
            if (
                self._shutdown_started
                or self._backend_switch_in_progress
                or self._has_active_request()
            ):
                return
        if self.user_activity_prompt_active:
            return

        is_open, _, _ = self._get_llm_circuit_status()
        if is_open:
            return

        with self.request_lock:
            if (
                self._shutdown_started
                or self._backend_switch_in_progress
                or self._has_active_request()
                or self._heartbeat_active
                or self.sm.current_state != State.IDLE_LISTEN
            ):
                return
            self._heartbeat_active = True
            self._heartbeat_cancel_event = asyncio.Event()
            self._heartbeat_cancel_reason = None

        max_jobs = self._int_config_value(
            config.get("schedule", "max_due_jobs_per_heartbeat", default=1),
            default=1,
            minimum=1,
        )
        try:
            for _ in range(max_jobs):
                try:
                    scheduled_claim = self.schedule_manager.claim_due_job()
                except Exception as exc:
                    log_event(
                        logger,
                        logging.ERROR,
                        "schedule.claim_failed",
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
                    return
                if scheduled_claim is None:
                    return

                heartbeat_id = self._build_utterance_id()
                log_event(
                    logger,
                    logging.INFO,
                    "schedule.poll_claimed",
                    heartbeat_id=heartbeat_id,
                    schedule_id=scheduled_claim.get("schedule_id"),
                )
                start_result = self.pipeline_runtime.begin_turn(
                    TurnSource.SCHEDULE,
                    request_id=heartbeat_id,
                )
                if (
                    not start_result.decision.accepted
                    or start_result.lease is None
                ):
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_INTERRUPTED,
                        heartbeat_id=heartbeat_id,
                        error_type="runtime_busy",
                        error_message=start_result.decision.reason,
                    )
                    return
                pipeline_turn_id = start_result.lease.context.turn_id
                outcome = "incomplete"
                try:
                    outcome = await self._execute_scheduled_job_request(heartbeat_id, scheduled_claim)
                except asyncio.CancelledError:
                    outcome = "cancelled"
                    raise
                except Exception as exc:
                    outcome = f"exception:{type(exc).__name__}"
                    log_event(
                        logger,
                        logging.ERROR,
                        "schedule.execution_failed",
                        heartbeat_id=heartbeat_id,
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
                finally:
                    self._complete_pipeline_turn(pipeline_turn_id, outcome=outcome)
                    log_event(
                        logger,
                        logging.INFO,
                        "schedule.poll_ended",
                        heartbeat_id=heartbeat_id,
                        schedule_id=scheduled_claim.get("schedule_id"),
                    )

                if self.sm.current_state != State.IDLE_LISTEN or self._has_active_request():
                    return
        finally:
            with self.request_lock:
                self._heartbeat_active = False
                self._heartbeat_cancel_event = None
                self._heartbeat_cancel_reason = None

    def _complete_scheduled_claim(
        self,
        scheduled_claim: dict,
        *,
        status: str,
        response_text: str = "",
        heartbeat_id: str,
        error_type: str | None = None,
        error_message: str | None = None,
    ) -> dict:
        result = self.schedule_manager.complete_claim(
            schedule_id=scheduled_claim["schedule_id"],
            claim_id=scheduled_claim["claim_id"],
            status=status,
            response_text=response_text,
            llm_request_id=heartbeat_id,
            error_type=error_type,
            error_message=error_message,
        )
        self.on_schedule_changed()
        return result

    def _build_scheduled_task_prompt(self, scheduled_claim: dict) -> str:
        schedule = scheduled_claim.get("schedule") or {}
        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M（%A）")
        report = schedule.get("report") or {}
        report_required = bool(report.get("required"))
        recipient = report.get("recipient")
        sections = [
            self._format_system_hint("你正在執行一個已確認的排程任務，不是一般閒聊 heartbeat。"),
            self._format_system_hint(f"目前時間：{current_time}"),
            self._format_system_hint(f"排程標題：{schedule.get('title')}"),
            self._format_system_hint(
                "只執行這個排程要求；不要順手做未授權的外部工具、網站、系統設定、檔案或相機操作。"
            ),
            self._format_system_hint(
                "若任務涉及今日天氣、新聞或其他即時事實，必須先用可用的即時資料來源查證，"
                "並在答案中註明來源名稱與查詢時間；若無法查證，請明確說明，不能臆測或捏造。"
            ),
        ]
        if report_required:
            sections.append(
                self._format_system_hint(
                    f"這個排程需要產生給 {recipient} 的 pending report。"
                    "請回傳可作為報告本文的精簡內容；不要假裝已經直接交付給收件人。"
                )
            )
        else:
            sections.append(
                self._format_system_hint(
                    "這個排程不需要產生報告。請回傳可以直接顯示或朗讀給現場使用者的簡短提醒。"
                )
            )
        sections.append(str(schedule.get("task_prompt") or "").strip())
        return "\n".join(section for section in sections if section)

    @staticmethod
    def _format_scheduled_spoken_text(response: str) -> str:
        text = " ".join(str(response or "").split())
        if len(text) > _HEARTBEAT_SPEAK_MAX_CHARS:
            text = text[: _HEARTBEAT_SPEAK_MAX_CHARS - 1].rstrip() + "…"
        return text

    async def _present_scheduled_no_report_response(self, heartbeat_id: str, response: str):
        spoken_text = self._format_scheduled_spoken_text(response)
        if not spoken_text:
            return
        self.on_message("assistant", spoken_text, update_existing=False)
        if self.output_muted:
            log_event(logger, logging.INFO, "schedule.response_text_only", heartbeat_id=heartbeat_id)
            return
        if not self.presence_tracker.is_present():
            log_event(
                logger,
                logging.INFO,
                "schedule.response_downgraded_to_ui",
                heartbeat_id=heartbeat_id,
                reason="no_presence",
            )
            return
        if self.sm.current_state != State.IDLE_LISTEN:
            log_event(
                logger,
                logging.INFO,
                "schedule.response_downgraded",
                heartbeat_id=heartbeat_id,
                reason="state_changed",
                state=self.sm.current_state.name,
            )
            return
        self._clear_interrupt_signal()
        self.audio_player.reset_interrupt()
        await self._speak_standalone_message_async(
            spoken_text,
            target_state=State.HOT_LISTEN,
        )

    def _present_pending_report_notice(self, scheduled_claim: dict, result: dict):
        report_id = result.get("report_id")
        if not report_id:
            return
        schedule = scheduled_claim.get("schedule") or {}
        report = schedule.get("report") or {}
        recipient = report.get("recipient") or "指定收件人"
        title = schedule.get("title") or "排程"
        self.on_message(
            "assistant",
            f"{recipient} 有一份排程報告待領取：{title}",
            update_existing=False,
        )

    async def _execute_scheduled_job_request(self, heartbeat_id: str, scheduled_claim: dict) -> str:
        prompt = self._build_scheduled_task_prompt(scheduled_claim)
        schedule = scheduled_claim.get("schedule") or {}
        log_llm_io(
            "llm_input",
            prompt,
            actor="Schedule",
            mode="schedule",
            request_id=heartbeat_id,
        )
        log_event(
            logger,
            logging.INFO,
            "schedule.execution_started",
            heartbeat_id=heartbeat_id,
            schedule_id=scheduled_claim.get("schedule_id"),
            title=schedule.get("title"),
        )

        llm_client = self.llm_client
        cancel_event = self._heartbeat_cancel_event
        gen = None
        full_response = ""
        completed_normally = False
        failure_reason = None
        termination_status = None
        stream_activity_count = 0
        last_stream_activity_at = 0.0
        request_started_at = time.monotonic()
        last_content_at = request_started_at

        try:
            gen = llm_client.send_message(prompt)
            first_token_received = False
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    termination_status = (
                        "preempted"
                        if self._heartbeat_cancel_reason == "preempted"
                        else "cancelled"
                    )
                    await llm_client.cancel()
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_INTERRUPTED,
                        response_text=full_response,
                        heartbeat_id=heartbeat_id,
                        error_type="cancelled",
                        error_message=(
                            "Schedule was preempted by user activity."
                            if termination_status == "preempted"
                            else "Schedule was cancelled."
                        ),
                    )
                    log_event(
                        logger,
                        logging.INFO,
                        f"schedule.{termination_status}",
                        heartbeat_id=heartbeat_id,
                        reason="cancel_requested",
                    )
                    return termination_status
                if self.sm.current_state != State.IDLE_LISTEN:
                    termination_status = "preempted"
                    await llm_client.cancel()
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_INTERRUPTED,
                        response_text=full_response,
                        heartbeat_id=heartbeat_id,
                        error_type="state_changed",
                        error_message=self.sm.current_state.name,
                    )
                    log_event(
                        logger,
                        logging.INFO,
                        "schedule.preempted",
                        heartbeat_id=heartbeat_id,
                        reason="state_changed",
                        state=self.sm.current_state.name,
                    )
                    return termination_status

                timeout_stage, timeout = self._next_llm_stream_timeout(
                    first_token_received,
                    request_started_at=request_started_at,
                    last_content_at=last_content_at,
                    backend_progress_at=getattr(llm_client, "last_backend_progress_at", None),
                )
                try:
                    chunk = await self._wait_for_heartbeat_chunk(gen, cancel_event, timeout)
                except StopAsyncIteration:
                    completed_normally = True
                    break
                except asyncio.CancelledError:
                    termination_status = (
                        "preempted"
                        if cancel_event is not None
                        and cancel_event.is_set()
                        and self._heartbeat_cancel_reason == "preempted"
                        else "cancelled"
                    )
                    await llm_client.cancel()
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_INTERRUPTED,
                        response_text=full_response,
                        heartbeat_id=heartbeat_id,
                        error_type="cancelled",
                        error_message="Schedule was cancelled.",
                    )
                    return termination_status
                except asyncio.TimeoutError:
                    await llm_client.cancel()
                    failure_reason = f"timeout:{timeout_stage}"
                    self._record_llm_failure(
                        mode="schedule",
                        reason=failure_reason,
                        request_id=heartbeat_id,
                    )
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_FAILED,
                        response_text=full_response,
                        heartbeat_id=heartbeat_id,
                        error_type="timeout",
                        error_message=timeout_stage,
                    )
                    log_event(
                        logger,
                        logging.WARNING,
                        "schedule.timeout",
                        heartbeat_id=heartbeat_id,
                        stage=timeout_stage,
                        timeout_seconds=timeout,
                        response_chars=len(full_response),
                        stream_activity_count=stream_activity_count,
                        seconds_since_stream_activity=(
                            f"{time.monotonic() - last_stream_activity_at:.3f}"
                            if last_stream_activity_at
                            else None
                        ),
                    )
                    return failure_reason

                if self._is_stream_activity_keepalive(chunk):
                    stream_activity_count += 1
                    last_stream_activity_at = time.monotonic()
                    continue
                last_content_at = time.monotonic()
                processed_output = self.llm_output_processor.process(chunk)
                if not processed_output.speakable:
                    continue
                chunk = processed_output.text
                first_token_received = True
                candidate_response = full_response + chunk
                backend_error_reason = self._classify_backend_error_response(candidate_response)
                if backend_error_reason:
                    full_response = candidate_response
                    failure_reason = f"backend_error_output:{backend_error_reason}"
                    self._record_llm_failure(
                        mode="schedule",
                        reason=failure_reason,
                        request_id=heartbeat_id,
                    )
                    self._complete_scheduled_claim(
                        scheduled_claim,
                        status=RUN_STATUS_FAILED,
                        response_text=full_response,
                        heartbeat_id=heartbeat_id,
                        error_type="backend_error_output",
                        error_message=backend_error_reason,
                    )
                    return failure_reason
                full_response = candidate_response

        except asyncio.CancelledError:
            termination_status = "cancelled"
            try:
                await llm_client.cancel()
            except Exception:
                pass
            self._complete_scheduled_claim(
                scheduled_claim,
                status=RUN_STATUS_INTERRUPTED,
                response_text=full_response,
                heartbeat_id=heartbeat_id,
                error_type="cancelled",
                error_message="Schedule coroutine was cancelled.",
            )
            raise
        except Exception as exc:
            failure_reason = f"exception:{type(exc).__name__}"
            self._record_llm_failure(
                mode="schedule",
                reason=failure_reason,
                request_id=heartbeat_id,
            )
            self._complete_scheduled_claim(
                scheduled_claim,
                status=RUN_STATUS_FAILED,
                response_text=full_response,
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            log_event(
                logger,
                logging.ERROR,
                "schedule.request_failed",
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return failure_reason
        finally:
            await self._close_async_generator(
                gen,
                event_name="schedule.generator_close_failed",
                heartbeat_id=heartbeat_id,
            )
            if completed_normally:
                status = "completed" if full_response.strip() else "empty_response"
            elif failure_reason:
                status = failure_reason
            elif termination_status:
                status = termination_status
            else:
                status = "incomplete"
            log_llm_io(
                "llm_output",
                full_response,
                actor="LLM",
                mode="schedule",
                request_id=heartbeat_id,
                status=status,
            )

        if not completed_normally or not full_response.strip():
            self._record_llm_failure(
                mode="schedule",
                reason="empty_response",
                request_id=heartbeat_id,
            )
            self._complete_scheduled_claim(
                scheduled_claim,
                status=RUN_STATUS_FAILED,
                response_text=full_response,
                heartbeat_id=heartbeat_id,
                error_type="empty_response",
                error_message="Schedule produced no response.",
            )
            return "empty_response"

        self._record_llm_success()
        result = self._complete_scheduled_claim(
            scheduled_claim,
            status=RUN_STATUS_COMPLETED,
            response_text=full_response,
            heartbeat_id=heartbeat_id,
        )
        if (schedule.get("report") or {}).get("required"):
            self._present_pending_report_notice(scheduled_claim, result)
        else:
            await self._present_scheduled_no_report_response(heartbeat_id, full_response)
        return "completed"

    async def _execute_heartbeat_request(self, heartbeat_id: str) -> str:
        prompt = self._build_heartbeat_prompt()
        log_llm_io(
            "llm_input",
            prompt,
            actor="Heartbeat",
            mode="heartbeat",
            request_id=heartbeat_id,
        )

        llm_client = self.llm_client
        full_response = ""
        completed_normally = False
        cancel_event = self._heartbeat_cancel_event
        gen = None
        failure_reason = None
        termination_status = None
        stream_activity_count = 0
        last_stream_activity_at = 0.0
        request_started_at = time.monotonic()
        last_content_at = request_started_at

        try:
            gen = llm_client.send_message(prompt)
            first_token_received = False

            while True:
                if cancel_event is not None and cancel_event.is_set():
                    termination_status = (
                        "preempted"
                        if self._heartbeat_cancel_reason == "preempted"
                        else "cancelled"
                    )
                    await llm_client.cancel()
                    log_event(
                        logger,
                        logging.INFO,
                        f"heartbeat.{termination_status}",
                        heartbeat_id=heartbeat_id,
                        reason="cancel_requested",
                    )
                    self._reset_heartbeat_nop_streak()
                    return termination_status
                if self.sm.current_state != State.IDLE_LISTEN:
                    termination_status = "preempted"
                    await llm_client.cancel()
                    log_event(
                        logger,
                        logging.INFO,
                        "heartbeat.preempted",
                        heartbeat_id=heartbeat_id,
                        reason="state_changed",
                        state=self.sm.current_state.name,
                    )
                    self._reset_heartbeat_nop_streak()
                    return termination_status

                timeout_stage, timeout = self._next_llm_stream_timeout(
                    first_token_received,
                    request_started_at=request_started_at,
                    last_content_at=last_content_at,
                    backend_progress_at=getattr(llm_client, "last_backend_progress_at", None),
                )
                try:
                    chunk = await self._wait_for_heartbeat_chunk(gen, cancel_event, timeout)
                except StopAsyncIteration:
                    completed_normally = True
                    break
                except asyncio.CancelledError:
                    termination_status = (
                        "preempted"
                        if cancel_event is not None
                        and cancel_event.is_set()
                        and self._heartbeat_cancel_reason == "preempted"
                        else "cancelled"
                    )
                    await llm_client.cancel()
                    log_event(
                        logger,
                        logging.INFO,
                        f"heartbeat.{termination_status}",
                        heartbeat_id=heartbeat_id,
                        reason="cancel_requested",
                    )
                    self._reset_heartbeat_nop_streak()
                    return termination_status
                except asyncio.TimeoutError:
                    await llm_client.cancel()
                    failure_reason = f"timeout:{timeout_stage}"
                    log_event(
                        logger,
                        logging.WARNING,
                        "heartbeat.timeout",
                        heartbeat_id=heartbeat_id,
                        stage=timeout_stage,
                        timeout_seconds=timeout,
                        response_chars=len(full_response),
                        stream_activity_count=stream_activity_count,
                        seconds_since_stream_activity=(
                            f"{time.monotonic() - last_stream_activity_at:.3f}"
                            if last_stream_activity_at
                            else None
                        ),
                    )
                    self._record_llm_failure(
                        mode="heartbeat",
                        reason=failure_reason,
                        request_id=heartbeat_id,
                    )
                    self._reset_heartbeat_nop_streak()
                    return failure_reason

                if self._is_stream_activity_keepalive(chunk):
                    stream_activity_count += 1
                    last_stream_activity_at = time.monotonic()
                    continue

                last_content_at = time.monotonic()
                processed_output = self.llm_output_processor.process(chunk)
                if not processed_output.speakable:
                    continue
                chunk = processed_output.text
                if not first_token_received:
                    first_token_received = True
                candidate_response = full_response + chunk
                backend_error_reason = self._classify_backend_error_response(candidate_response)
                if backend_error_reason:
                    full_response = candidate_response
                    failure_reason = f"backend_error_output:{backend_error_reason}"
                    self._record_llm_failure(
                        mode="heartbeat",
                        reason=failure_reason,
                        request_id=heartbeat_id,
                    )
                    log_event(
                        logger,
                        logging.ERROR,
                        "heartbeat.backend_error_output",
                        heartbeat_id=heartbeat_id,
                        reason=backend_error_reason,
                        response_head=full_response[:200],
                    )
                    self._reset_heartbeat_nop_streak()
                    return failure_reason
                full_response = candidate_response

        except asyncio.CancelledError:
            termination_status = "cancelled"
            try:
                await llm_client.cancel()
            except Exception:
                pass
            self._reset_heartbeat_nop_streak()
            raise
        except Exception as exc:
            failure_reason = f"exception:{type(exc).__name__}"
            self._record_llm_failure(
                mode="heartbeat",
                reason=failure_reason,
                request_id=heartbeat_id,
            )
            log_event(
                logger,
                logging.ERROR,
                "heartbeat.request_failed",
                heartbeat_id=heartbeat_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            self._reset_heartbeat_nop_streak()
            return failure_reason
        finally:
            await self._close_async_generator(
                gen,
                event_name="heartbeat.generator_close_failed",
                heartbeat_id=heartbeat_id,
            )
            if completed_normally:
                status = "completed" if full_response.strip() else "empty_response"
            elif failure_reason:
                status = failure_reason
            elif termination_status:
                status = termination_status
            else:
                status = "incomplete"
            log_llm_io(
                "llm_output",
                full_response,
                actor="LLM",
                mode="heartbeat",
                request_id=heartbeat_id,
                status=status,
            )

        if not completed_normally or not full_response.strip():
            self._reset_heartbeat_nop_streak()
            if completed_normally:
                log_event(
                    logger,
                    logging.INFO,
                    "heartbeat.empty_response",
                    heartbeat_id=heartbeat_id,
                )
            return "empty_response"

        self._record_llm_success()
        action, spoken_text = self._parse_heartbeat_response(full_response)
        log_event(
            logger,
            logging.INFO,
            "heartbeat.response_parsed",
            heartbeat_id=heartbeat_id,
            action=action,
            spoken_chars=len(spoken_text),
        )

        if action == "nop":
            await self._handle_heartbeat_nop(heartbeat_id)
            return "completed"
        self._reset_heartbeat_nop_streak()
        if action == "silent":
            log_event(logger, logging.INFO, "heartbeat.silent", heartbeat_id=heartbeat_id)
            return "completed"

        now = time.time()
        seconds_since_last = now - self._last_heartbeat_speak_time
        if seconds_since_last < _HEARTBEAT_SPEAK_MIN_INTERVAL:
            log_event(
                logger,
                logging.INFO,
                "heartbeat.speak_throttled",
                heartbeat_id=heartbeat_id,
                seconds_since_last=f"{seconds_since_last:.0f}",
            )
            return "completed"

        if self.sm.current_state != State.IDLE_LISTEN:
            log_event(
                logger,
                logging.INFO,
                "heartbeat.speak_downgraded",
                heartbeat_id=heartbeat_id,
                reason="state_changed",
                state=self.sm.current_state.name,
            )
            return "preempted"

        self.on_message("assistant", spoken_text, update_existing=False)

        if self.output_muted:
            self._last_heartbeat_speak_time = now
            log_event(
                logger,
                logging.INFO,
                "heartbeat.speak_text_only",
                heartbeat_id=heartbeat_id,
            )
            return "completed"

        if not self.presence_tracker.is_present():
            self._last_heartbeat_speak_time = now
            log_event(
                logger,
                logging.INFO,
                "heartbeat.speak_downgraded_to_ui",
                heartbeat_id=heartbeat_id,
                reason="no_presence",
            )
            return "completed"

        self._clear_interrupt_signal()
        self.audio_player.reset_interrupt()
        await self._speak_standalone_message_async(
            spoken_text,
            target_state=State.HOT_LISTEN,
        )
        if self.sm.current_state == State.HOT_LISTEN:
            self._last_heartbeat_speak_time = now
            log_event(
                logger,
                logging.INFO,
                "heartbeat.spoke",
                heartbeat_id=heartbeat_id,
                spoken_chars=len(spoken_text),
            )
        return "completed"

    def is_human_present(self) -> bool:
        return self.presence_tracker.is_present()

    def update_vad_min_silence(self, min_silence_duration_ms: int):
        with self.component_lock:
            self.vad.update_min_silence_duration(min_silence_duration_ms)
            self._reset_audio_pipeline_locked(clear_pre_roll=True, reset_vad=False)

    def update_tts_settings(self, *, voice: str | None = None, rate: str | None = None, volume: str | None = None):
        self.tts_engine.update_settings(voice=voice, rate=rate, volume=volume)

    def begin_manual_capture(self) -> bool:
        """Start command capture directly from the UI button."""
        if self.voice_paused:
            log_event(logger, logging.INFO, "manual_capture.rejected", reason="voice_paused")
            return False
        if self.user_activity_prompt_active:
            self.interrupt()
        if self.sm.current_state not in (State.IDLE_LISTEN, State.HOT_LISTEN):
            log_event(
                logger,
                logging.INFO,
                "manual_capture.rejected",
                reason="invalid_state",
                state=self.sm.current_state.name,
            )
            return False
        with self.component_lock:
            self._reset_audio_pipeline_locked(clear_pre_roll=True)
        self._mark_collecting_started()
        log_event(
            logger,
            logging.INFO,
            "manual_capture.started",
            previous_state=self.sm.current_state.name,
        )
        self._update_state(State.COLLECTING)
        return True

    async def _speak_prompt_and_enter_hot_listen(self, text: str):
        interrupted = False
        try:
            if self.sm.current_state != State.IDLE_LISTEN:
                return
            if self.user_activity_interrupt_signal:
                self.user_activity_interrupt_signal.clear()

            self.on_message("assistant", text, update_existing=False)
            self.audio_player.reset_interrupt()
            result = await self._speak_output(
                text,
                self.audio_player,
                self.user_activity_interrupt_signal,
            )
            if (
                result is not None
                and getattr(result, "played", True) is False
                and getattr(result, "reason", None) not in {"empty_text", "interrupted"}
            ):
                self.on_message("system", "語音播放失敗，請檢查 TTS backend 或網路連線。")
                return

            while (
                self.audio_player.is_playing
                and self.user_activity_interrupt_signal
                and not self.user_activity_interrupt_signal.is_set()
            ):
                await asyncio.sleep(0.05)

            interrupted = bool(
                self.user_activity_interrupt_signal
                and self.user_activity_interrupt_signal.is_set()
            )
            if (
                not interrupted
                and self.sm.current_state == State.IDLE_LISTEN
                and self._hot_listen_enabled()
            ):
                self._update_state(State.HOT_LISTEN)
        except Exception as e:
            logger.error(f"User activity prompt failed: {e}")
        finally:
            with self.activity_prompt_lock:
                self.user_activity_prompt_active = False
            if self.user_activity_interrupt_signal and interrupted:
                self.user_activity_interrupt_signal.clear()

    async def _speak_standalone_message_async(
        self,
        text: str,
        target_state: State = State.IDLE_LISTEN,
        *,
        voice_execution_generation: int | None = None,
    ):
        """Speak a standalone alert and then restore the target state."""
        if voice_execution_generation is not None and (
            not self._is_voice_execution_current(voice_execution_generation)
            or self.sm.current_state != State.SENDING
        ):
            return
        interrupted = False
        try:
            self._update_state(State.SPEAKING)
            self._clear_interrupt_signal()
            self.audio_player.reset_interrupt()
            result = await self._speak_output(
                text,
                self.audio_player,
                self.interrupt_signal,
            )
            if (
                result is not None
                and getattr(result, "played", True) is False
                and getattr(result, "reason", None) not in {"empty_text", "interrupted"}
            ):
                self.on_message("system", "語音播放失敗，請檢查 TTS backend 或網路連線。")
            while self.audio_player.is_playing and (not self.interrupt_signal or not self.interrupt_signal.is_set()):
                if not getattr(self, "voice_input_enabled", True):
                    self._drain_audio_status_events()
                await asyncio.sleep(0.05)
            interrupted = bool(self.interrupt_signal and self.interrupt_signal.is_set())
        except Exception as e:
            logger.warning(f"Standalone alert failed: {e}")
        finally:
            if not getattr(self, "voice_input_enabled", True):
                self._drain_audio_status_events()
            if not interrupted and self._is_voice_execution_current(voice_execution_generation):
                self._update_state(target_state)

    def deliver_pending_report_from_ui(
        self,
        *,
        recipient: str | None,
        schedule_id: str | None = None,
    ) -> tuple[bool, str | None]:
        """Explicit non-voice report delivery path for the schedule panel."""
        request_id = self._build_utterance_id()
        log_event(
            logger,
            logging.INFO,
            "schedule.ui_report_delivery_requested",
            request_id=request_id,
            recipient=recipient,
            schedule_id=schedule_id,
        )
        result = self.schedule_manager.prepare_report_delivery_for_recipient(
            recipient,
            request_id=request_id,
            schedule_id=schedule_id,
            sensitive_confirmed=False,
        )
        status = result.get("status")
        if status == "needs_confirmation":
            message = result.get("message_for_user") or "這份報告需要先用語音確認收件人。"
            log_event(
                logger,
                logging.INFO,
                "schedule.ui_report_delivery_blocked",
                request_id=request_id,
                recipient=recipient,
                schedule_id=schedule_id,
                status=status,
                reason="needs_confirmation",
            )
            self.on_message("assistant", message, update_existing=False)
            self.on_schedule_changed()
            return False, message
        reports = result.get("reports") or []
        if not reports:
            message = result.get("message_for_user") or "目前沒有可領取的排程報告。"
            log_event(
                logger,
                logging.INFO,
                "schedule.ui_report_delivery_blocked",
                request_id=request_id,
                recipient=recipient,
                schedule_id=schedule_id,
                status=status,
                reason="no_reports",
            )
            self.on_message("assistant", message, update_existing=False)
            return False, message

        report = reports[0]
        report_id = report.get("report_id")
        title = report.get("title") or "排程報告"
        body = report.get("body") or ""
        delivered_by = recipient or report.get("recipient")
        log_event(
            logger,
            logging.INFO,
            "schedule.ui_report_delivery_rendered",
            request_id=request_id,
            recipient=recipient,
            schedule_id=schedule_id,
            report_id=report_id,
            title=title,
            body_chars=len(body),
            report_count=len(reports),
        )
        self.on_message(
            "assistant",
            f"{delivered_by} 的排程報告：{title}\n\n{body}",
            update_existing=False,
        )
        mark_result = self.schedule_manager.mark_report_delivered(
            report_id,
            delivered_by=delivered_by,
            request_id=request_id,
        )
        if mark_result.get("status") != TOOL_STATUS_UPDATED:
            message = (
                mark_result.get("message_for_user")
                or "報告已顯示，但標記為已交付失敗，請稍後再檢查排程列表。"
            )
            log_event(
                logger,
                logging.WARNING,
                "schedule.ui_report_delivery_mark_failed",
                request_id=request_id,
                recipient=recipient,
                schedule_id=schedule_id,
                report_id=report_id,
                status=mark_result.get("status"),
                errors=mark_result.get("errors"),
            )
            self.on_schedule_changed()
            return False, message
        log_event(
            logger,
            logging.INFO,
            "schedule.ui_report_delivery_marked",
            request_id=request_id,
            recipient=recipient,
            schedule_id=schedule_id,
            report_id=report_id,
            delivered_by=delivered_by,
        )
        self.on_schedule_changed()
        return True, None

    def steer_text_message(self, text: str):
        """Send a text follow-up to the current foreground user turn."""
        with self.request_lock:
            active = self.pipeline_runtime.active
            future = self.state_context["current_llm_future"]
            client = self.state_context["current_llm_client"]
            generation = self.state_context.get("current_request_generation")
            if (
                self._shutdown_started or self._backend_switch_in_progress
                or not self.async_loop or future is None or future.done()
                or active is None or active.context.source not in {TurnSource.TEXT, TurnSource.VOICE}
                or not isinstance(client, BaseLLMClient) or not client.can_steer()
            ):
                return None

        async def steer():
            with self.request_lock:
                if (
                    self._shutdown_started or self._backend_switch_in_progress
                    or self.state_context["current_llm_future"] is not future or future.done()
                    or self._active_request_generation != generation
                    or self.pipeline_runtime.active is not active
                ):
                    return SteerResult.NOT_READY
            result = await client.steer_message(text)
            if result in {SteerResult.ACCEPTED, SteerResult.UNCONFIRMED}:
                self._mark_user_interaction()
                log_llm_io("llm_input", text, actor="使用者", mode="text",
                           request_id=active.context.request_id)
            return result

        try:
            return self._submit_coroutine(steer())
        except RuntimeError:
            return None

    def send_text_message(self, text: str, *, system_context: str | None = None):
        """Start a text-mode LLM request from the UI."""
        if not text.strip():
            log_event(logger, logging.INFO, "llm.request_rejected", mode="text", reason="empty")
            return False, "empty"
        if not self.async_loop:
            log_event(logger, logging.WARNING, "llm.request_rejected", mode="text", reason="loop_unavailable")
            return False, "unavailable"
        if not self.can_accept_text_message():
            log_event(logger, logging.INFO, "llm.request_rejected", mode="text", reason="busy")
            return False, "busy"
        request_id = self._build_utterance_id()
        log_event(
            logger,
            logging.INFO,
            "llm.request_started",
            mode="text",
            request_id=request_id,
            prompt_chars=len(text),
        )
        log_event(
            logger,
            logging.DEBUG,
            "llm.prompt_text",
            mode="text",
            request_id=request_id,
            prompt=text,
        )
        self._mark_user_interaction()
        llm_client = self.llm_client
        if self._should_skip_llm_request(mode="text", request_id=request_id):
            return True, None
        previous_task = getattr(self, "_active_request_task", None)
        if not (isinstance(previous_task, asyncio.Future) and not previous_task.done()):
            self._clear_interrupt_signal()
        try:
            self._submit_request(
                self._execute_text_llm_request(
                    text,
                    llm_client=llm_client,
                    request_id=request_id,
                    system_context=system_context,
                ),
                llm_client,
                source=TurnSource.TEXT,
                request_id=request_id,
            )
        except RuntimeError as exc:
            if (str(exc) not in ("LLM backend is switching or shutting down.",
                                "Pipeline Turn is no longer active.")
                    and not str(exc).startswith("Pipeline runtime is busy:")):
                raise
            log_event(
                logger,
                logging.INFO,
                "llm.request_rejected",
                mode="text",
                reason="backend_switch_or_shutdown",
            )
            return False, "busy"
        return True, None

    async def _execute_text_llm_request(
        self,
        text: str,
        llm_client=None,
        request_id: str | None = None,
        system_context: str | None = None,
    ):
        """Use the existing streaming speech pipeline when voice output was selected."""
        if getattr(self, 'voice_output_enabled', False):
            self._update_state(State.SENDING)
            self.audio_player.reset_interrupt()
            text = self._build_llm_text(
                text,
                speaker_name=None,
                interrupt_notice=self._consume_pending_interrupt_notice(),
                request_id=request_id,
                extra_system_hint=system_context,
            )
            return await self._execute_llm_request(
                text, llm_client=llm_client, request_id=request_id, input_mode="text"
            )
        llm_client = llm_client or self.llm_client
        self._update_state(State.SENDING)
        self.pipeline_runtime.mark("llm_started_at")

        self.audio_player.interrupt()
        self.audio_player.reset_interrupt()
        interrupt_notice = self._consume_pending_interrupt_notice()
        llm_text = self._build_llm_text(
            text,
            speaker_name=None,
            interrupt_notice=interrupt_notice,
            request_id=request_id,
            extra_system_hint=system_context,
        )

        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M（%A）")
        prompt = self._build_llm_prompt(llm_text, current_time=current_time)
        log_llm_io(
            "llm_input",
            prompt,
            actor="使用者",
            mode="text",
            request_id=request_id,
        )
        if interrupt_notice:
            log_event(
                logger,
                logging.DEBUG,
                "llm.interrupt_notice_applied",
                request_id=request_id,
                mode="text",
            )

        full_response = ""
        pending_response_whitespace = ""
        completed_normally = False
        failure_reason = None
        should_refresh_session = False
        interrupted = False
        gen = None
        llm_stream_active = False
        request_started_at = time.monotonic()
        last_content_at = request_started_at
        progress = _TurnProgress(self, speak=False)
        try:
            self.chunker.reset()
            llm_stream_active = True
            gen = self._open_chat_stream(llm_client, prompt)

            while True:
                if not self._is_current_request_context():
                    interrupted = True
                    break
                if self.interrupt_signal and self.interrupt_signal.is_set():
                    interrupted = True
                    log_event(logger, logging.INFO, "llm.request_interrupted", mode="text", request_id=request_id)
                    if self._is_current_request_context():
                        await llm_client.cancel()
                    break

                timeout_stage, timeout = self._next_llm_stream_timeout(
                    bool(full_response),
                    request_started_at=request_started_at,
                    last_content_at=last_content_at,
                    backend_progress_at=getattr(llm_client, "last_backend_progress_at", None),
                )
                try:
                    chunk = await asyncio.wait_for(gen.__anext__(), timeout=timeout)
                except StopAsyncIteration:
                    completed_normally = True
                    break
                except asyncio.TimeoutError:
                    if self._is_current_request_context():
                        await llm_client.cancel()
                    failure_reason = f"timeout:{timeout_stage}"
                    should_refresh_session = True
                    log_event(
                        logger,
                        logging.ERROR,
                        "llm.timeout",
                        mode="text",
                        request_id=request_id,
                        stage=timeout_stage,
                        timeout_seconds=timeout,
                        response_chars=len(full_response),
                    )
                    self.on_message("assistant", full_response + "\n\n⚠️ 連線逾時，請再試一次。")
                    return

                if isinstance(chunk, AgentProgress):
                    progress.update(chunk)
                    continue

                if self._is_stream_activity_keepalive(chunk):
                    continue

                last_content_at = time.monotonic()
                if not self._is_current_request_context():
                    interrupted = True
                    break

                processed_output = self.llm_output_processor.process(chunk)
                if not processed_output.speakable:
                    continue
                chunk = processed_output.text

                chunk, pending_response_whitespace = self._normalize_response_chunk(
                    full_response,
                    pending_response_whitespace,
                    chunk,
                )
                if not chunk:
                    continue

                if not full_response:
                    self.pipeline_runtime.mark("llm_first_token_at")

                candidate_response = full_response + chunk
                backend_error_reason = self._classify_backend_error_response(candidate_response)
                if backend_error_reason:
                    full_response = candidate_response
                    failure_reason = f"backend_error_output:{backend_error_reason}"
                    should_refresh_session = True
                    log_event(
                        logger,
                        logging.ERROR,
                        "llm.backend_error_output",
                        mode="text",
                        request_id=request_id,
                        reason=backend_error_reason,
                        response_head=full_response[:200],
                    )
                    self.on_message("assistant", _LLM_BACKEND_ERROR_MESSAGE)
                    break

                full_response = candidate_response
                self.on_message("assistant", full_response)

            llm_stream_active = False

        except asyncio.CancelledError:
            interrupted = True
            if llm_stream_active and self._is_current_request_context():
                try:
                    await llm_client.cancel()
                except Exception:
                    pass
            raise
        except Exception as e:
            if not self._is_current_request_context():
                interrupted = True
                return
            failure_reason = f"exception:{type(e).__name__}"
            should_refresh_session = True
            logger.error(f"[文字輸入] LLM 錯誤：{e}")
            if not full_response:
                error_message = (
                    _LLM_BACKEND_ERROR_MESSAGE
                    if isinstance(e, LLMBackendUnavailableError)
                    else "⚠️ 發生錯誤，請稍後再試。"
                )
                self.on_message("assistant", error_message)
        finally:
            await progress.close(interrupted=interrupted or not self._is_current_request_context())
            if gen is not None:
                try:
                    await gen.aclose()
                except Exception:
                    logger.debug("Failed to close text LLM generator.", exc_info=True)
            if self._is_current_request_context():
                self.chunker.reset()
            response_status = (
                "interrupted"
                if interrupted
                else failure_reason or (
                    "completed" if completed_normally and full_response
                    else "empty_response" if completed_normally
                    else "interrupted"
                )
            )
            log_llm_io(
                "llm_output",
                full_response,
                actor="LLM",
                mode="text",
                request_id=request_id,
                status=response_status,
            )
            if completed_normally and full_response and not failure_reason and not interrupted:
                log_event(
                    logger,
                    logging.INFO,
                    "llm.completed",
                    mode="text",
                    request_id=request_id,
                    response_chars=len(full_response),
                    completion_reason="completed",
                )
                self._record_llm_success()
                self._mark_session_activity()
                self._mark_delivered_reports_for_request(
                    request_id,
                    response_text=full_response,
                )
            elif completed_normally and not interrupted:
                failure_reason = "empty_response"
                should_refresh_session = True
                self.on_message("assistant", _LLM_EMPTY_RESPONSE_MESSAGE)
            if failure_reason:
                self._record_llm_failure(mode="text", reason=failure_reason, request_id=request_id)
                if should_refresh_session:
                    try:
                        await self._refresh_session_async()
                    except Exception:
                        logger.exception("Failed to refresh LLM session after text request failure.")
            if failure_reason or not (completed_normally and full_response):
                self._clear_report_delivery_for_request(request_id)
            if full_response:
                log_event(
                    logger,
                    logging.DEBUG,
                    "llm.response_text",
                    mode="text",
                    request_id=request_id,
                    response=full_response,
                )

            turn_id = _REQUEST_CONTEXT_TURN_ID.get()
            if turn_id is not None:
                if failure_reason:
                    self._complete_pipeline_turn(turn_id, outcome=failure_reason)
                elif interrupted:
                    self._complete_pipeline_turn(turn_id, outcome="interrupted")

            if self._is_current_request_context():
                self._update_state(State.IDLE_LISTEN)
