import pytest
import numpy as np
import queue
import time
import asyncio
import os
import inspect
import threading
from concurrent.futures import Future, TimeoutError as FutureTimeoutError
from datetime import datetime
from unittest.mock import MagicMock, patch, AsyncMock, ANY, call
from core.assistant import (
    VoiceAssistant,
    VoiceTurnTiming,
    _REQUEST_CONTEXT_GENERATION,
    _REQUEST_CONTEXT_TURN_ID,
)
from core.audio_player import PlaybackChunk, PlaybackProgressSnapshot
from core.pipeline.messages import TurnSource
from core.pipeline.runtime import (
    PipelineRuntime,
    PipelineSettings,
    RuntimeMode,
    RuntimeSelection,
)
from core.state_machine import State
from core.transcriber import NOISY_TRANSCRIPT_PLACEHOLDER
from llm.base_client import (
    AgentProgress,
    BaseLLMClient,
    LLMBackendUnavailableError,
    STREAM_ACTIVITY_KEEPALIVE,
)


@pytest.mark.asyncio
async def test_cancelled_heartbeat_wait_closes_pending_generator_read():
    entered = asyncio.Event()
    closed = asyncio.Event()

    async def stream():
        try:
            entered.set()
            await asyncio.Event().wait()
            yield "unused"
        finally:
            closed.set()

    gen = stream()
    assistant = VoiceAssistant.__new__(VoiceAssistant)
    existing_tasks = asyncio.all_tasks()
    task = asyncio.create_task(assistant._wait_for_heartbeat_chunk(gen, None, 60))
    await entered.wait()
    task.cancel()
    try:
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed.is_set()
        await gen.aclose()
    finally:
        # Clean up the orphan reader even when running against the broken code.
        pending_reads = asyncio.all_tasks() - existing_tasks
        for pending in pending_reads:
            pending.cancel()
        await asyncio.gather(*pending_reads, return_exceptions=True)


def _close_coroutine_tree(coro):
    if not inspect.iscoroutine(coro):
        return

    frame = getattr(coro, "cr_frame", None)
    if frame is not None:
        request_coro = frame.f_locals.get("request_coro")
        if inspect.iscoroutine(request_coro):
            _close_coroutine_tree(request_coro)

    coro.close()


def _mock_submit_returning(future):
    def _submit(coro):
        _close_coroutine_tree(coro)
        return future

    return MagicMock(side_effect=_submit)


def _mock_submit_returning_many(futures):
    pending = list(futures)

    def _submit(coro):
        _close_coroutine_tree(coro)
        return pending.pop(0)

    return MagicMock(side_effect=_submit)


@pytest.fixture
def mock_assistant(mocker):

    mocker.patch("core.assistant.AudioCapture")
    mocker.patch("core.assistant.AudioPlayer")
    mocker.patch("core.assistant.VoiceAssistant._create_voice_activity_detector")
    mocker.patch("core.assistant.BackgroundTranscriber")
    mocker.patch("core.assistant.WakeWordDetector")
    mocker.patch("core.assistant.SentenceBuilder")
    mocker.patch("core.assistant.create_llm_client")
    mocker.patch("core.assistant.SemanticChunker")
    mocker.patch("core.assistant.create_tts_engine")
    mocker.patch("core.assistant.WhisperAudioArchive")
    mocker.patch("core.speaker_recognizer.SpeakerRecognizer")
    mocker.patch("core.assistant.HeartbeatScheduler")
    mocker.patch("core.assistant.SchedulePoller")
    mocker.patch("core.assistant.ScheduleManager")


    def config_get(section, key, default=None):
        values = {
            ("audio", "input_sample_rate"): 16000,
            ("audio", "output_sample_rate"): 24000,
            ("audio", "input_block_size"): 512,
            ("audio", "output_block_size"): 512,
            ("vad", "threshold"): 0.5,
            ("vad", "min_silence_duration_ms"): 1500,
            ("vad", "speech_pad_ms"): 30,
            ("vad", "endpoint_grace_ms"): 400,
            ("vad", "fallback_silence_duration_ms"): 2500,
            ("vad", "fallback_silence_rms_threshold"): 0.003,
            ("vad", "no_speech_timeout_seconds"): 10,
            ("vad", "command_timeout_seconds"): 20,
            ("whisper", "model_size"): "tiny",
            ("whisper", "device"): "cpu",
            ("whisper", "compute_type"): "int8",
            ("whisper", "language"): "zh",
            ("whisper", "initial_prompt"): "",
            ("whisper_audio_archive", "enabled"): True,
            ("whisper_audio_archive", "directory"): "whisper_audio_archive",
            ("whisper_audio_archive", "write_transcript_sidecar"): True,
            ("wake_word", "model_dir"): "models",
            ("speaker_recognition", "enabled"): True,
            ("speaker_recognition", "profile_dir"): "voice_profiles",
            ("speaker_recognition", "threshold"): 0.8,
            ("speaker_recognition", "min_duration_seconds"): 2.0,
            ("speaker_recognition", "min_score_margin"): 0.02,
            ("semantic_chunker", "split_punctuation"): ["。", "！", "？"],
            ("semantic_chunker", "also_split"): [],
            ("tts", "voice"): "test_voice",
            ("tts", "rate"): "+0%",
            ("tts", "volume"): "+0%",
            ("hot_listen", "enabled"): True,
            ("hot_listen", "timeout_seconds"): 8.0,
            ("llm", "active_backend"): "antigravity_cli",
            ("llm", "antigravity_cli"): {},
            ("llm", "claude_code"): {},
            ("llm", "codex_cli"): {},
            ("llm", "response_timeout_seconds"): 90.0,
            ("llm", "first_token_timeout_seconds"): 90.0,
            ("llm", "stream_idle_timeout_seconds"): 15.0,
            ("llm", "session_timeout_minutes"): 5,
            ("user_activity_prompt", "enabled"): True,
            ("user_activity_prompt", "text"): "請問需要我幫忙嗎？",
            ("heartbeat", "enabled"): True,
            ("heartbeat", "interval_minutes"): 10,
            ("whiteboard", "enabled"): False,
            ("presence_detection", "enabled"): True,
            ("presence_detection", "ttl_seconds"): 300,
            ("presence_detection", "audio_triggers_presence"): True,
            ("presence_detection", "input_triggers_presence"): True,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mocker.patch("core.assistant.config.set")


    mocker.patch("asyncio.new_event_loop", return_value=MagicMock())

    assistant = VoiceAssistant()
    assistant.schedule_manager.claim_due_job.return_value = None
    assistant.llm_client.cancel = AsyncMock()
    assistant.speaker_recognizer.is_available.return_value = True
    assistant.speaker_recognizer.identify.return_value = None
    assistant.sentence_builder.add_chunk.return_value = None
    assistant.async_loop = MagicMock()
    assistant.interrupt_signal = MagicMock()
    assistant.interrupt_signal.is_set.return_value = False
    assistant.user_activity_interrupt_signal = MagicMock()
    assistant.user_activity_interrupt_signal.is_set.return_value = False
    assistant._submit_coroutine = _mock_submit_returning(MagicMock())
    assistant.heartbeat.start.return_value.result.return_value = None
    assistant.heartbeat.stop.return_value.result.return_value = None
    assistant.heartbeat.is_enabled = True
    assistant.schedule_poller.start.return_value.result.return_value = None
    assistant.schedule_poller.stop.return_value.result.return_value = None
    assistant.schedule_poller.is_enabled = True
    assistant._heartbeat_within_active_window = MagicMock(return_value=True)

    return assistant

def test_assistant_init(mock_assistant):
    assert mock_assistant.running == False
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

def test_assistant_init_disables_speaker_recognizer_when_backend_unavailable(mocker):
    mocker.patch("core.assistant.AudioCapture")
    mocker.patch("core.assistant.AudioPlayer")
    mocker.patch("core.assistant.VoiceAssistant._create_voice_activity_detector")
    mocker.patch("core.assistant.BackgroundTranscriber")
    mocker.patch("core.assistant.WakeWordDetector")
    mocker.patch("core.assistant.SentenceBuilder")
    mocker.patch("core.assistant.create_llm_client")
    mocker.patch("core.assistant.SemanticChunker")
    mocker.patch("core.assistant.create_tts_engine")
    mocker.patch("core.assistant.WhisperAudioArchive")
    recognizer_cls = mocker.patch("core.speaker_recognizer.SpeakerRecognizer")
    recognizer_cls.return_value.is_available.return_value = False

    def config_get(section, key, default=None):
        values = {
            ("audio", "input_sample_rate"): 16000,
            ("audio", "output_sample_rate"): 24000,
            ("audio", "input_block_size"): 512,
            ("audio", "output_block_size"): 512,
            ("vad", "threshold"): 0.5,
            ("vad", "min_silence_duration_ms"): 1500,
            ("vad", "speech_pad_ms"): 30,
            ("whisper", "model_size"): "tiny",
            ("whisper", "device"): "cpu",
            ("whisper", "compute_type"): "int8",
            ("whisper", "language"): "zh",
            ("whisper", "initial_prompt"): "",
            ("whisper_audio_archive", "enabled"): False,
            ("speaker_recognition", "enabled"): True,
            ("speaker_recognition", "profile_dir"): "voice_profiles",
            ("speaker_recognition", "threshold"): 0.8,
            ("speaker_recognition", "min_duration_seconds"): 2.0,
            ("speaker_recognition", "min_score_margin"): 0.02,
            ("wake_word", "model_dir"): "models",
            ("semantic_chunker", "split_punctuation"): ["。", "！", "？"],
            ("semantic_chunker", "also_split"): [],
            ("tts", "voice"): "test_voice",
            ("tts", "rate"): "+0%",
            ("tts", "volume"): "+0%",
            ("hot_listen", "enabled"): True,
            ("hot_listen", "timeout_seconds"): 8.0,
            ("llm", "active_backend"): "antigravity_cli",
            ("llm", "antigravity_cli"): {},
            ("llm", "codex_cli"): {},
            ("llm", "response_timeout_seconds"): 90.0,
            ("llm", "first_token_timeout_seconds"): 90.0,
            ("llm", "stream_idle_timeout_seconds"): 15.0,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mocker.patch("asyncio.new_event_loop", return_value=MagicMock())

    assistant = VoiceAssistant()

    assert assistant.speaker_recognizer is None

def test_clear_request_ignores_non_current_future(mock_assistant):
    current_future = MagicMock()
    other_future = MagicMock()
    mock_assistant.state_context["current_llm_future"] = current_future
    mock_assistant.state_context["current_llm_client"] = mock_assistant.llm_client

    mock_assistant._clear_request(other_future)

    assert mock_assistant.state_context["current_llm_future"] is current_future
    assert mock_assistant.state_context["current_llm_client"] is mock_assistant.llm_client

def test_submit_coroutine_closes_failed_submission(mock_assistant, mocker):
    async def sample():
        await asyncio.sleep(0)

    coro = sample()
    mocker.patch("asyncio.run_coroutine_threadsafe", side_effect=RuntimeError("boom"))

    with pytest.raises(RuntimeError, match="boom"):
        VoiceAssistant._submit_coroutine(mock_assistant, coro)

    assert coro.cr_frame is None

def test_assistant_start_stop(mock_assistant, mocker):
    with patch("threading.Thread") as mock_thread:

        spy_warmup = mocker.spy(mock_assistant, "_warm_up_llm")
        mock_assistant.start()
        assert mock_assistant.running == True
        spy_warmup.assert_called_once()

        mock_assistant.stop()
        assert mock_assistant.running == False
        mock_assistant.async_loop.call_soon_threadsafe.assert_called()


def test_prepare_for_gui_waits_for_whisper_and_llm(mock_assistant):
    ready_future = MagicMock()
    mock_assistant._ensure_async_loop = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(ready_future)
    mock_assistant.transcriber.wait_until_ready.side_effect = [False, True]
    mock_assistant.transcriber.load_error = None
    statuses = []

    mock_assistant.prepare_for_gui(status_callback=statuses.append)

    mock_assistant._ensure_async_loop.assert_called_once_with(wait_until_ready=True)
    mock_assistant._submit_coroutine.assert_called_once()
    ready_future.result.assert_called_once_with(timeout=60.0)
    assert mock_assistant.transcriber.wait_until_ready.call_count == 2
    assert "準備 LLM backend..." in statuses
    assert "載入 Whisper 語音辨識模型..." in statuses
    assert statuses[-1] == "預備完成，啟動 GUI..."


def test_prepare_for_gui_waits_for_tts_warmup_when_enabled(mock_assistant):
    llm_future = MagicMock()
    tts_future = MagicMock()
    tts_future.result.return_value = {"ok": True, "warmup_seconds": 1.25}
    mock_assistant.tts_engine.backend = "bluemagpie"
    mock_assistant.tts_engine.warm_on_start = True
    mock_assistant.tts_engine.warm_up = AsyncMock(return_value={"ok": True})
    mock_assistant._ensure_async_loop = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning_many(
        [llm_future, tts_future]
    )
    mock_assistant.transcriber.wait_until_ready.return_value = True
    mock_assistant.transcriber.load_error = None
    statuses = []

    mock_assistant.prepare_for_gui(status_callback=statuses.append)

    mock_assistant._ensure_async_loop.assert_called_once_with(wait_until_ready=True)
    assert mock_assistant._submit_coroutine.call_count == 2
    llm_future.result.assert_called_once_with(timeout=60.0)
    tts_future.result.assert_called_once_with(timeout=180.0)
    mock_assistant.tts_engine.warm_up.assert_called_once()
    assert any("BlueMagpie TTS" in status for status in statuses)


def test_prepare_for_gui_raises_when_tts_warmup_fails(mock_assistant):
    llm_future = MagicMock()
    tts_future = MagicMock()
    tts_future.result.return_value = {
        "ok": False,
        "reason": "warmup_failed",
        "error_type": "RuntimeError",
    }
    mock_assistant.tts_engine.backend = "bluemagpie"
    mock_assistant.tts_engine.warm_on_start = True
    mock_assistant.tts_engine.warm_up = AsyncMock(return_value={"ok": False})
    mock_assistant._ensure_async_loop = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning_many(
        [llm_future, tts_future]
    )
    mock_assistant.transcriber.wait_until_ready.return_value = True
    mock_assistant.transcriber.load_error = None

    with pytest.raises(RuntimeError, match="BlueMagpie TTS warmup failed"):
        mock_assistant.prepare_for_gui()

    llm_future.result.assert_called_once_with(timeout=60.0)
    tts_future.result.assert_called_once_with(timeout=180.0)


def test_prepare_for_gui_raises_when_whisper_load_fails(mock_assistant):
    load_error = RuntimeError("load failed")
    mock_assistant._ensure_async_loop = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(MagicMock())
    mock_assistant.transcriber.wait_until_ready.return_value = False
    mock_assistant.transcriber.load_error = load_error

    with pytest.raises(RuntimeError, match="Whisper model failed to load"):
        mock_assistant.prepare_for_gui()


def test_prepare_for_gui_uses_text_when_windows_blocks_whisper(mock_assistant):
    transcriber = mock_assistant.transcriber
    transcriber.wait_until_ready.return_value = False
    transcriber.load_error = ImportError(
        "DLL load failed while importing _ext: 應用程式控制原則已封鎖此檔案。"
    )
    llm_ready = MagicMock()
    mock_assistant._ensure_async_loop = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(llm_ready)

    mock_assistant.prepare_for_gui()

    transcriber.close.assert_called_once()
    llm_ready.result.assert_called_once_with(timeout=60.0)
    assert not mock_assistant.voice_input_enabled
    assert mock_assistant.voice_paused
    assert mock_assistant.voice_output_enabled
    assert "Windows" in mock_assistant.voice_input_unavailable_reason
    assert mock_assistant.transcriber is None
    assert not mock_assistant.begin_manual_capture()


def test_assistant_uses_text_when_windows_blocks_vad(mock_assistant):
    error = OSError("loading the voice activity detector failed")
    error.winerror = 4551
    mock_assistant._create_voice_activity_detector.side_effect = error

    assistant = VoiceAssistant()

    assert not assistant.voice_input_enabled
    assert assistant.vad is None
    assert assistant.transcriber is None
    assert assistant.wake_word is None
    assert "Windows" in assistant.voice_input_unavailable_reason


def test_assistant_start_rolls_back_on_capture_failure(mock_assistant):
    mock_assistant.capture.start.side_effect = RuntimeError("mic unavailable")

    with patch("threading.Thread") as mock_thread, pytest.raises(RuntimeError, match="mic unavailable"):
        mock_thread.return_value = MagicMock()
        mock_assistant.start()

    assert mock_assistant.running is False
    mock_assistant.capture.stop.assert_called_once()
    mock_assistant.audio_player.stop.assert_called_once()
    mock_assistant.tts_engine.close.assert_called_once()
    mock_assistant.llm_client.aclose.assert_called_once()
    mock_assistant.async_loop.call_soon_threadsafe.assert_called()

def test_assistant_stop_without_async_loop(mock_assistant):
    mock_assistant.async_loop = None

    mock_assistant.stop()

    mock_assistant.capture.stop.assert_called_once()
    mock_assistant.audio_player.stop.assert_called_once()

def test_assistant_stop_interrupts_active_work_before_periodic_services(mock_assistant, mocker):
    events = []
    mock_assistant.sm.transition(State.HOT_LISTEN)
    mock_assistant.user_activity_prompt_active = True
    mocker.patch.object(
        mock_assistant,
        "interrupt",
        side_effect=lambda: events.append("interrupt"),
    )
    mock_assistant.capture.stop.side_effect = lambda: events.append("capture")
    mocker.patch.object(
        mock_assistant,
        "_stop_periodic_services_until",
        side_effect=lambda _deadline: events.append("periodic"),
    )
    mocker.patch.object(mock_assistant, "_close_tts_engine")
    mocker.patch.object(mock_assistant, "_close_llm_client")
    mocker.patch.object(mock_assistant, "_stop_async_loop_and_join", return_value=True)

    mock_assistant.stop()

    assert events[:3] == ["interrupt", "capture", "periodic"]


def test_periodic_service_stops_share_one_deadline(mock_assistant, mocker):
    schedule_future = MagicMock()
    heartbeat_future = MagicMock()
    schedule_future.result.side_effect = FutureTimeoutError()
    heartbeat_future.result.side_effect = FutureTimeoutError()
    mock_assistant.schedule_poller.stop.return_value = schedule_future
    mock_assistant.heartbeat.stop.return_value = heartbeat_future
    mocker.patch(
        "core.assistant.time.monotonic",
        side_effect=[100.0, 105.0],
    )

    mock_assistant._stop_periodic_services_until(105.0)

    mock_assistant.schedule_poller.stop.assert_called_once_with(mock_assistant.async_loop)
    mock_assistant.heartbeat.stop.assert_called_once_with(mock_assistant.async_loop)
    schedule_future.result.assert_called_once_with(timeout=5.0)
    heartbeat_future.result.assert_called_once_with(timeout=0.0)
    schedule_future.cancel.assert_called_once()
    heartbeat_future.cancel.assert_called_once()


def test_clear_callbacks_prevents_late_ui_notifications(mock_assistant):
    state_callback = MagicMock()
    message_callback = MagicMock()
    mock_assistant.set_callbacks(state_callback, message_callback)

    mock_assistant.clear_callbacks()
    mock_assistant.on_state_change(State.SENDING)
    mock_assistant.on_message("assistant", "late")

    state_callback.assert_not_called()
    message_callback.assert_not_called()


def test_close_llm_client_timeout_logs_warning_and_cancels_future(mock_assistant, mocker):
    future = MagicMock()
    future.result.side_effect = FutureTimeoutError()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)
    log_event = mocker.patch("core.assistant.log_event")
    llm_client = MagicMock()
    llm_client.aclose = AsyncMock()

    mock_assistant._close_llm_client(llm_client)

    future.cancel.assert_called_once()
    timeout_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.client_close_timeout"]
    assert len(timeout_calls) == 1

def test_close_llm_client_timeout_kills_process(mock_assistant, mocker):
    future = MagicMock()
    future.result.side_effect = FutureTimeoutError()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)
    mocker.patch("core.assistant.log_event")
    process = MagicMock()
    process.returncode = None
    process.pid = None
    llm_client = MagicMock()
    llm_client.process = process
    llm_client.aclose = AsyncMock()

    mock_assistant._close_llm_client(llm_client)

    future.cancel.assert_called_once()
    process.kill.assert_called_once()


def test_prepared_resource_cleanup_is_idempotent_with_stopped_loop(mock_assistant, mocker):
    mock_assistant.async_loop.is_running.return_value = False
    mock_assistant.async_thread = None
    force_terminate = mocker.patch.object(mock_assistant, "_force_terminate_llm_process")

    mock_assistant.shutdown_prepared_resources()
    mock_assistant.shutdown_prepared_resources()

    mock_assistant.tts_engine.close.assert_called_once()
    mock_assistant.llm_client.aclose.assert_not_called()
    force_terminate.assert_called_once_with(
        mock_assistant.llm_client,
        reason="event_loop_not_running",
    )


def test_stop_async_loop_queues_stop_before_loop_is_running(mock_assistant):
    mock_assistant.async_loop.is_running.return_value = False
    mock_assistant.async_thread = MagicMock()
    mock_assistant.async_thread.is_alive.return_value = True

    mock_assistant._stop_async_loop_and_join()

    mock_assistant.async_loop.call_soon_threadsafe.assert_called_once_with(
        mock_assistant.async_loop.stop
    )
    mock_assistant.async_thread.join.assert_called_once_with(timeout=1)

def test_assistant_warm_up_llm(mock_assistant, mocker):
    """O-2: _warm_up_llm schedules _start_acp when supported."""
    mock_assistant.llm_client._start_acp = AsyncMock()
    mock_assistant.async_loop = MagicMock()

    mock_assistant._warm_up_llm()
    mock_assistant._submit_coroutine.assert_called_once()

def test_assistant_interrupt(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SPEAKING)
    mock_future = MagicMock()
    mock_assistant.state_context["current_llm_future"] = mock_future

    mock_assistant.interrupt()

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    mock_assistant.audio_player.interrupt.assert_called_once()
    mock_future.cancel.assert_called_once()
    assert mock_assistant.state_context["current_llm_future"] is None
    mock_assistant.llm_client.cancel.assert_called_once()


    mock_assistant.chunker.reset.assert_called_once()
    assert mock_assistant.sentence_builder.reset.call_count >= 1
    assert mock_assistant.vad.reset_states.call_count >= 1
    assert mock_assistant.wake_word.reset_stream.call_count >= 1


def test_cancelled_pipeline_metrics_are_emitted_once_after_silence(
    mock_assistant,
    mocker,
):
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    started = runtime.begin_turn(TurnSource.VOICE)
    turn_id = started.lease.context.turn_id
    runtime.mark("cancel_requested_at", timestamp=10.0)
    runtime.cancel_active("interrupt:test")
    log_event_mock = mocker.patch("core.assistant.log_event")

    # The async request owner can finish before the audio callback confirms
    # silence.  It must not publish a premature or duplicate record.
    assert mock_assistant._complete_pipeline_turn(turn_id) is False
    assert log_event_mock.call_count == 0

    runtime.mark_turn(turn_id, "software_silent_at", timestamp=10.025)
    assert mock_assistant._emit_cancelled_pipeline_metrics(turn_id) is True
    assert mock_assistant._emit_cancelled_pipeline_metrics(turn_id) is False

    metric_calls = [
        item
        for item in log_event_mock.call_args_list
        if len(item.args) >= 3 and item.args[2] == "pipeline.turn_metrics"
    ]
    assert len(metric_calls) == 1
    assert metric_calls[0].kwargs["outcome"] == "cancelled"
    assert metric_calls[0].kwargs["completed"] is False
    assert metric_calls[0].kwargs["interruption_to_silence_ms"] == pytest.approx(25.0)

def test_assistant_interrupt_resume_collecting(mock_assistant):
    mock_assistant.sm.transition(State.SPEAKING)
    mock_future = MagicMock()
    mock_assistant.state_context["current_llm_future"] = mock_future

    mock_assistant.interrupt(resume_collecting=True)

    assert mock_assistant.sm.current_state == State.COLLECTING
    mock_future.cancel.assert_called_once()
    mock_assistant.audio_player.interrupt.assert_called_once()


def test_set_voice_enabled_from_sending_keeps_busy_state(mock_assistant):
    mock_assistant.sm.transition(State.SENDING)

    mock_assistant.set_voice_enabled(True)

    assert mock_assistant.voice_paused is False
    assert mock_assistant.sm.current_state == State.SENDING

def test_set_voice_enabled_from_text_mode_interrupts_active_request(mock_assistant):
    mock_assistant.voice_paused = True
    mock_assistant.sm.transition(State.SENDING)
    mock_future = MagicMock()
    mock_assistant.state_context["current_llm_future"] = mock_future

    mock_assistant.set_voice_enabled(True)

    assert mock_assistant.voice_paused is False
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    mock_future.cancel.assert_called_once()
    mock_assistant.llm_client.cancel.assert_called_once()


@pytest.mark.asyncio
async def test_submit_request_clears_only_matching_future(mock_assistant):
    release_first = asyncio.Event()

    async def first_request():
        await release_first.wait()

    mock_assistant._submit_coroutine = lambda coro: asyncio.create_task(coro)

    first_future = mock_assistant._submit_request(first_request(), mock_assistant.llm_client)
    replacement_future = MagicMock()
    mock_assistant.state_context["current_llm_future"] = replacement_future

    release_first.set()
    await first_future

    assert mock_assistant.state_context["current_llm_future"] is replacement_future

    mock_assistant._clear_request(replacement_future)

    assert mock_assistant.state_context["current_llm_future"] is None


@pytest.mark.asyncio
async def test_cancel_unstarted_request_releases_coroutine_and_pipeline(mock_assistant):
    mock_assistant.async_loop = asyncio.get_running_loop()
    mock_assistant._submit_coroutine = asyncio.create_task
    request = asyncio.sleep(0)
    future = mock_assistant._submit_request(request, mock_assistant.llm_client)
    turn_id = mock_assistant.pipeline_runtime.active.context.turn_id

    future.cancel()
    with pytest.raises(asyncio.CancelledError):
        await future
    await asyncio.sleep(0)

    assert request.cr_frame is None
    assert mock_assistant.pipeline_runtime.terminal_outcome(turn_id) == "cancelled"
    assert mock_assistant.state_context["current_llm_future"] is None


@pytest.mark.asyncio
async def test_submit_request_rejected_during_backend_switch_closes_coroutine(mock_assistant):
    mock_assistant._backend_switch_in_progress = True
    request_coro = asyncio.sleep(0)

    with pytest.raises(RuntimeError, match="backend is switching"):
        mock_assistant._submit_request(request_coro, mock_assistant.llm_client)

    assert request_coro.cr_frame is None

def test_assistant_on_state_change(mock_assistant):
    callback = MagicMock()
    mock_assistant.set_callbacks(callback, None)
    mock_assistant.on_state_change(State.SENDING)
    callback.assert_called_with(State.SENDING)

def test_assistant_on_message(mock_assistant):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, callback)
    mock_assistant.on_message("user", "hello")
    callback.assert_called_with("user", "hello")

def test_assistant_on_message_can_request_new_bubble(mock_assistant):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, callback)

    mock_assistant.on_message("assistant", "hello", update_existing=False)

    callback.assert_called_once_with("assistant", "hello", update_existing=False)

def test_assistant_on_message_can_include_speaker_name(mock_assistant):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, callback)

    mock_assistant.on_message("user", "hello", speaker_name="PersonB")

    callback.assert_called_once_with("user", "hello", speaker_name="PersonB")

def test_assistant_on_session_refreshed(mock_assistant):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, None, callback)

    mock_assistant.on_session_refreshed()

    callback.assert_called_once_with()

def test_normalize_response_chunk_trims_prefix_and_buffers_whitespace():
    chunk, pending = VoiceAssistant._normalize_response_chunk("", "", "\n\n  hello")
    assert (chunk, pending) == ("hello", "")

    chunk, pending = VoiceAssistant._normalize_response_chunk("", "", "\n\t")
    assert chunk == ""
    assert pending == "\n\t"

    chunk, pending = VoiceAssistant._normalize_response_chunk("hello", pending, "\n\nnext")
    assert (chunk, pending) == ("\n\nnext", "")


def test_normalize_response_chunk_collapses_thinking_newlines():
    pending = ""
    chunk, pending = VoiceAssistant._normalize_response_chunk("please wait.", pending, "\n\n\n")
    assert chunk == ""

    chunk, pending = VoiceAssistant._normalize_response_chunk("please wait.", pending, "\n\nsearch result")
    assert (chunk, pending) == ("\n\nsearch result", "")


def test_classify_backend_error_response_detects_codex_unavailable_message():
    assert (
        VoiceAssistant._classify_backend_error_response("無法連線至本地 Codex 助理。")
        == "client_error_text"
    )


@pytest.mark.parametrize(
    "message",
    [
        "LLM backend is not ready. Please check that the CLI is installed and logged in.",
        "OpenCode CLI backend 尚未就緒，請確認 opencode 已安裝。",
        "Codex CLI 尚未登入，請先在終端執行 codex login。",
    ],
)
def test_classify_backend_error_response_detects_legacy_unavailable_messages(message):
    assert VoiceAssistant._classify_backend_error_response(message) == "client_error_text"


def test_assistant_change_backend(mock_assistant, mocker):
    mocker.patch("core.assistant.config.set")
    assert mock_assistant.change_backend("claude_code") is True
    assert mock_assistant.llm_client is not None

def test_assistant_change_backend_closes_old_client(mock_assistant, mocker):
    old_client = mock_assistant.llm_client
    new_client = MagicMock()
    mocker.patch("core.assistant.config.set")
    mocker.patch("core.assistant.create_llm_client", return_value=new_client)
    spy_close = mocker.spy(mock_assistant, "_close_llm_client")

    assert mock_assistant.change_backend("claude_code") is True

    assert mock_assistant.llm_client is new_client
    spy_close.assert_called_once_with(old_client)

def test_assistant_change_backend_waits_for_ensure_ready_before_commit(mock_assistant, mocker):
    new_client = MagicMock()
    order = []
    mocker.patch("core.assistant.create_llm_client", return_value=new_client)
    mocker.patch.object(
        mock_assistant,
        "_ensure_llm_client_ready_blocking",
        side_effect=lambda _client: order.append("ensure"),
    )
    mocker.patch("core.assistant.config.set", side_effect=lambda *args, **kwargs: order.append("set"))
    mocker.patch.object(mock_assistant, "_close_llm_client", side_effect=lambda _client: order.append("close"))

    assert mock_assistant.change_backend("claude_code") is True

    assert order == ["ensure", "set", "close"]
    assert mock_assistant.llm_client is new_client

def test_assistant_change_backend_rolls_back_when_ensure_ready_fails(mock_assistant, mocker):
    old_client = mock_assistant.llm_client
    new_client = MagicMock()
    mocker.patch("core.assistant.create_llm_client", return_value=new_client)
    mock_set = mocker.patch("core.assistant.config.set")
    mock_close = mocker.patch.object(mock_assistant, "_close_llm_client")
    mocker.patch.object(
        mock_assistant,
        "_ensure_llm_client_ready_blocking",
        side_effect=RuntimeError("OpenCode startup failed"),
    )

    assert mock_assistant.change_backend("opencode_cli") is False

    assert mock_assistant.llm_client is old_client
    mock_set.assert_not_called()
    mock_close.assert_called_once_with(new_client)
    assert "OpenCode startup failed" in mock_assistant.last_backend_switch_error


def test_assistant_change_backend_keeps_old_client_when_config_update_fails(mock_assistant, mocker):
    old_client = mock_assistant.llm_client
    new_client = MagicMock()
    mocker.patch("core.assistant.create_llm_client", return_value=new_client)
    mocker.patch("core.assistant.config.set", side_effect=OSError("config unavailable"))
    mock_close = mocker.patch.object(mock_assistant, "_close_llm_client")

    assert mock_assistant.change_backend("claude_code") is False

    assert mock_assistant.llm_client is old_client
    mock_close.assert_called_once_with(new_client)
    assert "config unavailable" in mock_assistant.last_backend_switch_error

def test_assistant_change_backend_rejected_while_busy(mock_assistant, mocker):
    mock_set = mocker.patch("core.assistant.config.set")
    mock_future = MagicMock()
    mock_future.done.return_value = False
    mock_assistant.state_context["current_llm_future"] = mock_future

    result = mock_assistant.change_backend("claude_code")

    assert result is False
    mock_set.assert_not_called()


def test_assistant_change_backend_aborts_if_state_changes_before_commit(mock_assistant, mocker):
    old_client = mock_assistant.llm_client
    new_client = MagicMock()
    mocker.patch("core.assistant.create_llm_client", return_value=new_client)
    mock_set = mocker.patch("core.assistant.config.set")
    mock_close = mocker.patch.object(mock_assistant, "_close_llm_client")

    def become_busy(_client):
        mock_assistant.sm.transition(State.COLLECTING)

    mocker.patch.object(
        mock_assistant,
        "_ensure_llm_client_ready_blocking",
        side_effect=become_busy,
    )

    assert mock_assistant.change_backend("claude_code") is False

    assert mock_assistant.llm_client is old_client
    mock_set.assert_not_called()
    mock_close.assert_called_once_with(new_client)


def test_send_text_message_handles_switch_race_as_busy(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "can_accept_text_message", return_value=True)

    def reject_request(request_coro, _llm_client, **_kwargs):
        request_coro.close()
        raise RuntimeError("LLM backend is switching or shutting down.")

    mocker.patch.object(mock_assistant, "_submit_request", side_effect=reject_request)

    assert mock_assistant.send_text_message("hello") == (False, "busy")

def test_interrupt_ignored_when_idle(mock_assistant):
    mock_assistant.interrupt()

    mock_assistant.audio_player.interrupt.assert_not_called()
    mock_assistant.llm_client.cancel.assert_not_called()


def test_interrupt_cancels_registered_request_before_busy_state_update(mock_assistant):
    mock_future = MagicMock()
    mock_future.done.return_value = False
    mock_assistant.state_context["current_llm_future"] = mock_future
    mock_assistant.state_context["current_llm_client"] = mock_assistant.llm_client

    interrupted = mock_assistant.interrupt()

    assert interrupted is True
    mock_future.cancel.assert_called_once()
    mock_assistant.llm_client.cancel.assert_called_once()
    assert mock_assistant.state_context["current_llm_future"] is None

def test_interrupt_from_collecting_returns_idle(mock_assistant):
    mock_assistant.sm.transition(State.COLLECTING)

    interrupted = mock_assistant.interrupt()

    assert interrupted is True
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

@pytest.mark.asyncio
async def test_assistant_tts_worker_cancel(mock_assistant, mocker):
    q = asyncio.Queue()
    await q.put("test")
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocked_synthesis(*_args, **_kwargs):
        started.set()
        await release.wait()
        if False:
            yield None

    mock_assistant.tts_engine.synthesize_stream = blocked_synthesis
    task = asyncio.create_task(mock_assistant._tts_worker(q))
    await started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    await asyncio.wait_for(q.join(), timeout=0.1)

@pytest.mark.asyncio
async def test_assistant_tts_worker_none(mock_assistant, mocker):
    """BUG-11 fix: sentinel None calls q.task_done()."""
    q = asyncio.Queue()
    await q.put(None)
    await mock_assistant._tts_worker(q)
    assert q.empty()

@pytest.mark.asyncio
async def test_assistant_tts_worker_error(mock_assistant, mocker):
    q = asyncio.Queue()
    await q.put("error_sentence")

    async def mock_synthesize(*args, **kwargs):
        raise Exception("tts error")
        if False:
            yield None
    mock_assistant.tts_engine.synthesize_stream = mock_synthesize

    await q.put(None)
    await mock_assistant._tts_worker(q)


@pytest.mark.asyncio
async def test_v25_tts_worker_is_the_only_playback_owner(mock_assistant, mocker):
    q = asyncio.Queue()
    await q.put("stream this")
    await q.put(None)
    mock_assistant.pipeline_runtime = MagicMock()
    mock_assistant.audio_player.play.return_value = True
    mock_assistant._is_current_request_context = MagicMock(return_value=True)
    observed = {}

    async def synthesize_stream(text, interrupt_signal, **kwargs):
        observed.update(text=text, interrupt_signal=interrupt_signal, **kwargs)
        yield PlaybackChunk(
            pcm_data=np.ones(8, dtype=np.int16),
            response_generation=41,
            turn_id="turn-tts-owner",
        )

    mock_assistant.tts_engine.synthesize_stream = synthesize_stream
    generation_token = _REQUEST_CONTEXT_GENERATION.set(41)
    turn_token = _REQUEST_CONTEXT_TURN_ID.set("turn-tts-owner")
    try:
        await mock_assistant._tts_worker(q)
    finally:
        _REQUEST_CONTEXT_TURN_ID.reset(turn_token)
        _REQUEST_CONTEXT_GENERATION.reset(generation_token)

    assert observed["text"] == "stream this"
    assert observed["response_generation"] == 41
    assert observed["turn_id"] == "turn-tts-owner"
    mock_assistant.audio_player.play.assert_called_once()
    mock_assistant.tts_engine.speak_stream.assert_not_called()
    mock_assistant.pipeline_runtime.mark.assert_any_call("tts_started_at")
    mock_assistant.pipeline_runtime.mark.assert_any_call("tts_first_chunk_at")


@pytest.mark.asyncio
async def test_tts_backpressure_does_not_block_async_cancellation(mock_assistant):
    q = asyncio.Queue()
    await q.put("speech")
    await q.put(None)
    entered = threading.Event()
    released = threading.Event()
    event_loop_thread = threading.get_ident()
    playback_threads = []

    def blocking_play(*args, **kwargs):
        playback_threads.append(threading.get_ident())
        entered.set()
        released.wait(timeout=1.0)
        return True

    async def synthesize_stream(*args, **kwargs):
        yield PlaybackChunk(pcm_data=np.ones(8, dtype=np.int16))

    mock_assistant.audio_player.play = blocking_play
    mock_assistant.tts_engine.synthesize_stream = synthesize_stream
    task = asyncio.create_task(mock_assistant._tts_worker(q))
    try:
        for _ in range(100):
            if entered.is_set():
                break
            await asyncio.sleep(0.005)
        assert entered.is_set()
        assert len(playback_threads) == 1
        assert playback_threads[0] != event_loop_thread
    finally:
        released.set()
        await task


@pytest.mark.asyncio
async def test_v25_tts_worker_reports_empty_audio_once(mock_assistant):
    q = asyncio.Queue()
    await q.put("first sentence")
    await q.put("second sentence")
    await q.put(None)
    mock_assistant.pipeline_runtime = MagicMock()
    mock_assistant._is_current_request_context = MagicMock(return_value=True)
    mock_assistant.on_message = MagicMock()

    async def synthesize_stream(*_args, **_kwargs):
        if False:
            yield None

    mock_assistant.tts_engine.synthesize_stream = synthesize_stream

    await mock_assistant._tts_worker(q)

    mock_assistant.audio_player.play.assert_not_called()
    mock_assistant.on_message.assert_called_once_with(
        "system",
        "語音播放失敗，請檢查 TTS backend 或網路連線。",
    )

def test_perception_loop_wake_word_trigger(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.wake_word.detect.return_value = "愛管家"
    mock_assistant.running = True

    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]

    def stop_after_one_loop(*args):
        mock_assistant.running = False
        return "愛管家"
    mock_assistant.wake_word.detect.side_effect = stop_after_one_loop

    mock_assistant._perception_loop()
    assert mock_assistant.sm.current_state == State.COLLECTING

def test_perception_loop_wake_word_trigger_sending(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    mocker.patch.object(mock_assistant, "_effective_endpoint_grace_seconds", return_value=0.0)
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True

    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]
    mock_assistant.sentence_builder.add_chunk.side_effect = [np.zeros(16000), None]

    def stop_after_one_loop(*args):
        mock_assistant.running = False
        return "愛管家"
    mock_assistant.wake_word.detect.side_effect = stop_after_one_loop

    mock_assistant._perception_loop()
    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant._start_execution_thread.assert_called_once()

def test_perception_loop_timeout(mock_assistant, mocker):
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 70.0
    mock_assistant.sentence_builder.flush_partial.return_value = None
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    queued_chunks = iter([np.zeros(512, dtype=np.int16)])

    def get_then_stop(*_args, **_kwargs):
        try:
            return next(queued_chunks)
        except StopIteration:
            mock_assistant.running = False
            raise queue.Empty()

    audio_queue.get.side_effect = get_then_stop

    with patch("time.monotonic", side_effect=[100.0, 120.0, 120.0, 120.0, 120.0, 120.0, 120.0]):
        mock_assistant._perception_loop()

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    mock_assistant.sentence_builder.flush_partial.assert_not_called()

def test_perception_loop_timeout_flushes_partial_audio_into_execution(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 70.0
    mock_assistant._speech_started_at = 70.0
    partial_audio = np.ones(16000, dtype=np.float32)
    mock_assistant.sentence_builder.flush_partial.return_value = partial_audio
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    queued_chunks = iter([np.zeros(512, dtype=np.int16)])

    def get_then_stop(*_args, **_kwargs):
        try:
            return next(queued_chunks)
        except StopIteration:
            mock_assistant.running = False
            raise queue.Empty()

    audio_queue.get.side_effect = get_then_stop

    with patch("time.monotonic", side_effect=[100.0, 120.0, 120.0, 120.0, 120.0, 120.0, 120.0]):
        mock_assistant._perception_loop()

    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant._start_execution_thread.assert_called_once()
    np.testing.assert_array_equal(
        mock_assistant._start_execution_thread.call_args.args[0],
        partial_audio,
    )
    timing = mock_assistant._start_execution_thread.call_args.kwargs["timing"]
    assert timing.speech_ended_at is None
    assert timing.endpoint_committed_at == 120.0
    assert timing.endpoint_reason == "max_utterance_timeout"
    mock_assistant.sentence_builder.flush_partial.assert_called_once()

def test_perception_loop_timeout_sends_long_partial_audio(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 70.0
    mock_assistant._speech_started_at = 70.0
    partial_audio = np.ones(19 * 16000, dtype=np.float32)
    mock_assistant.sentence_builder.flush_partial.return_value = partial_audio
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    queued_chunks = iter([np.zeros(512, dtype=np.int16)])

    def get_then_stop(*_args, **_kwargs):
        try:
            return next(queued_chunks)
        except StopIteration:
            mock_assistant.running = False
            raise queue.Empty()

    audio_queue.get.side_effect = get_then_stop

    with patch("time.monotonic", side_effect=[100.0, 120.0, 120.0, 120.0, 120.0, 120.0, 120.0]):
        mock_assistant._perception_loop()

    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant._start_execution_thread.assert_called_once()
    np.testing.assert_array_equal(
        mock_assistant._start_execution_thread.call_args.args[0],
        partial_audio,
    )
    timing = mock_assistant._start_execution_thread.call_args.kwargs["timing"]
    assert timing.speech_ended_at is None
    assert timing.endpoint_committed_at == 120.0
    assert timing.endpoint_reason == "max_utterance_timeout"
    mock_assistant.sentence_builder.flush_partial.assert_called_once()


def test_perception_loop_collecting_timeout_runs_when_audio_queue_is_empty(mock_assistant, mocker):
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 70.0
    mock_assistant.sentence_builder.flush_partial.return_value = None
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True

    def stop_and_raise(*_args, **_kwargs):
        mock_assistant.running = False
        raise queue.Empty()

    audio_queue.get.side_effect = stop_and_raise
    mocker.patch("core.assistant.time.monotonic", return_value=100.0)

    mock_assistant._perception_loop()

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    mock_assistant.sentence_builder.flush_partial.assert_not_called()


def test_collecting_timeout_is_anchored_to_actual_speech_start(mock_assistant, mocker):
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 1.0
    mock_assistant._speech_started_at = 95.0
    mocker.patch("core.assistant.time.monotonic", return_value=100.0)

    timed_out = mock_assistant._handle_collecting_timeout()

    assert timed_out is False
    assert mock_assistant.sm.current_state == State.COLLECTING
    mock_assistant.sentence_builder.flush_partial.assert_not_called()


def test_stale_vad_event_is_discarded_after_pipeline_reset(mock_assistant):
    stale_generation = mock_assistant._audio_pipeline_generation
    with mock_assistant.component_lock:
        mock_assistant._reset_audio_pipeline_locked(clear_pre_roll=True)
    mock_assistant.sentence_builder.add_chunk.reset_mock()

    accepted, result = mock_assistant._consume_sentence_chunk(
        np.zeros(512, dtype=np.int16),
        {"start": 0.0},
        stale_generation,
    )

    assert accepted is False
    assert result is None
    mock_assistant.sentence_builder.add_chunk.assert_not_called()


def test_endpoint_grace_merges_quick_speech_restart(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    mocker.patch(
        "core.assistant.time.monotonic",
        side_effect=[100.0, 100.1, 101.0, 101.5],
    )
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 90.0
    mock_assistant._speech_started_at = 90.0
    generation = mock_assistant._audio_pipeline_generation
    first_segment = np.ones(8000, dtype=np.float32)
    second_segment = np.full(4000, 2.0, dtype=np.float32)

    assert mock_assistant._queue_pending_endpoint(first_segment, generation) is True
    assert mock_assistant._handle_pending_endpoint() is False
    assert mock_assistant._resume_pending_endpoint(generation) is True
    assert mock_assistant._queue_pending_endpoint(second_segment, generation) is True
    mock_assistant._pending_endpoint_deadline = 99.0
    mock_assistant.wake_word.reset_stream.reset_mock()

    assert mock_assistant._handle_pending_endpoint() is True
    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant.wake_word.reset_stream.assert_called_once()
    submitted_audio = mock_assistant._start_execution_thread.call_args.args[0]
    np.testing.assert_array_equal(
        submitted_audio,
        np.concatenate([first_segment, second_segment]),
    )
    timing = mock_assistant._start_execution_thread.call_args.kwargs["timing"]
    assert timing.speech_ended_at == 101.0
    assert timing.endpoint_committed_at == 101.5
    assert timing.endpoint_reason == "vad_grace"


def test_fallback_silence_finishes_vad_start_without_end(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_start_execution_thread")
    mocker.patch("core.assistant.time.monotonic", return_value=100.0)
    mock_assistant.sm.transition(State.COLLECTING)
    mock_assistant._collecting_started_at = 80.0
    mock_assistant._speech_started_at = 85.0
    mock_assistant.is_vad_speaking = True
    mock_assistant._fallback_silence_started_at = 90.0
    partial_audio = np.ones(16000, dtype=np.float32)
    mock_assistant.sentence_builder.has_partial_audio.return_value = True
    mock_assistant.sentence_builder.flush_partial.return_value = partial_audio
    generation = mock_assistant._audio_pipeline_generation

    committed = mock_assistant._handle_fallback_silence(
        np.zeros(512, dtype=np.int16),
        generation,
    )

    assert committed is True
    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant._start_execution_thread.assert_called_once()
    np.testing.assert_array_equal(
        mock_assistant._start_execution_thread.call_args.args[0],
        partial_audio,
    )
    timing = mock_assistant._start_execution_thread.call_args.kwargs["timing"]
    assert timing.speech_ended_at == 90.0
    assert timing.endpoint_committed_at == 100.0
    assert timing.endpoint_reason == "fallback_silence"


def test_collecting_timeout_rejects_tiny_partial(mock_assistant):
    tiny_partial = np.ones(1000, dtype=np.int16)

    assert mock_assistant._should_send_timeout_partial(tiny_partial, 20.0) is False

def test_perception_loop_hot_listen_trigger(mock_assistant, mocker):
    mock_assistant.sm.transition(State.HOT_LISTEN)
    mock_assistant.sm._hot_listen_start_time = time.monotonic() - 1.0

    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]

    mock_assistant.vad.process_chunk.return_value = {'start': 0.0}

    def stop_loop(*args, **kwargs):
        mock_assistant.running = False
        return None
    mock_assistant.wake_word.detect.side_effect = stop_loop

    mock_assistant._perception_loop()
    assert mock_assistant.sm.current_state == State.COLLECTING

def test_perception_loop_hot_listen_timeout(mock_assistant, mocker):
    mock_assistant.sm.transition(State.HOT_LISTEN)
    mock_assistant.sm._hot_listen_start_time = time.monotonic() - 10.0

    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    audio_queue.get.side_effect = [queue.Empty()]

    orig_check = mock_assistant.sm.check_hot_listen_timeout
    def side_effect():
        res = orig_check()
        if res: mock_assistant.running = False
        return res
    mock_assistant.sm.check_hot_listen_timeout = side_effect

    mock_assistant._perception_loop()
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

@pytest.mark.parametrize("hot_listen_enabled", [False, True])
def test_execution_func_no_text_reopens_configured_listening(mock_assistant, mocker, hot_listen_enabled):
    mocker.patch.object(mock_assistant, "_hot_listen_enabled", return_value=hot_listen_enabled)
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = ""
    mock_assistant._execution_func(np.zeros(16000))
    mock_assistant.whisper_audio_archive.save.assert_called_once()
    mock_assistant.whisper_audio_archive.write_transcript_sidecar.assert_called_once()
    assert mock_assistant.sm.current_state == (State.HOT_LISTEN if hot_listen_enabled else State.IDLE_LISTEN)


@pytest.mark.asyncio
async def test_noisy_transcript_allows_an_immediate_voice_retry(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = NOISY_TRANSCRIPT_PLACEHOLDER
    mock_assistant.audio_player.is_playing = False
    speak = mocker.patch.object(mock_assistant, "_speak_output", new_callable=AsyncMock)
    pending = []
    mocker.patch.object(mock_assistant, "_submit_coroutine", side_effect=pending.append)

    mock_assistant._execution_func(
        np.zeros(16000), execution_generation=mock_assistant._current_voice_execution_generation()
    )
    assert len(pending) == 1
    await pending[0]

    speak.assert_awaited_once()
    mock_assistant.llm_client.send_message.assert_not_called()
    assert mock_assistant.sm.current_state == State.HOT_LISTEN

def test_execution_func_with_text(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = "hello"

    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)
    mock_assistant._execution_func(np.zeros(16000))

    mock_assistant.chunker.reset.assert_called_once()
    mock_assistant.whisper_audio_archive.save.assert_called_once()
    mock_assistant.whisper_audio_archive.write_transcript_sidecar.assert_called_once()
    assert mock_assistant.state_context["current_llm_future"] is future


def test_v25_voice_turn_exists_before_stt_and_reuses_lease(mock_assistant, mocker):
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    mock_assistant.sm.transition(State.SENDING)
    observed = {}

    def transcribe(_audio):
        active = runtime.active
        assert active is not None
        observed["turn_id_during_stt"] = active.context.turn_id
        observed["trace_during_stt"] = runtime.trace_snapshot(
            active.context.turn_id
        )
        return "hello"

    def submit(request_coro, _llm_client, **kwargs):
        _close_coroutine_tree(request_coro)
        observed["submitted_lease"] = kwargs["pipeline_lease"]
        return MagicMock()

    mock_assistant.transcriber.transcribe.side_effect = transcribe
    mocker.patch.object(mock_assistant, "_submit_request", side_effect=submit)

    mock_assistant._execution_func(
        np.zeros(16000),
        utterance_id="voice-before-stt",
        timing=VoiceTurnTiming(
            speech_ended_at=10.0,
            endpoint_committed_at=10.4,
            endpoint_reason="vad_grace",
        ),
    )

    active = runtime.active
    assert active is not None
    assert observed["turn_id_during_stt"] == active.context.turn_id
    assert observed["submitted_lease"] is active
    assert "stt_started_at" in observed["trace_during_stt"]["points"]
    snapshot = runtime.trace_snapshot(active.context.turn_id)
    assert snapshot["metrics_ms"]["speech_end_to_endpoint_ms"] == pytest.approx(400.0)
    assert snapshot["points"]["speech_ended_at"] < snapshot["points"]["endpoint_committed_at"]
    assert snapshot["points"]["endpoint_committed_at"] <= snapshot["points"]["stt_started_at"]
    runtime.complete(active.context.turn_id)

def test_execution_func_drops_stale_generation_after_interrupt(mock_assistant):
    mock_assistant.sm.transition(State.SENDING)
    stale_generation = mock_assistant._next_voice_execution_generation()

    assert mock_assistant.interrupt(resume_collecting=True) is True
    assert mock_assistant._current_voice_execution_generation() > stale_generation

    mock_assistant._submit_coroutine.reset_mock()
    mock_assistant.on_message = MagicMock()
    mock_assistant._execute_llm_request = AsyncMock()
    mock_assistant.transcriber.transcribe.return_value = "stale transcript"
    mock_assistant.sm.transition(State.SENDING)

    mock_assistant._execution_func(np.zeros(16000), stale_generation)

    mock_assistant.speaker_recognizer.identify.assert_not_called()
    mock_assistant.on_message.assert_not_called()
    mock_assistant._execute_llm_request.assert_not_called()
    mock_assistant._submit_coroutine.assert_not_called()
    mock_assistant.whisper_audio_archive.write_transcript_sidecar.assert_called_once()
    assert mock_assistant.sm.current_state == State.SENDING

def test_execution_func_skips_llm_for_entire_unreliable_whisper_turn(mock_assistant):
    """Noisy transcript stays local and prompts the user to retry without hitting the LLM."""
    mock_assistant.sm.transition(State.SENDING)
    replacement_text = "(聲音雜亂, 系統無法辨識)"
    mock_assistant.transcriber.transcribe.return_value = replacement_text
    mock_assistant.on_message = MagicMock()
    mock_assistant._execute_llm_request = AsyncMock()

    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)

    mock_assistant._execution_func(np.zeros(16000))

    mock_assistant.on_message.assert_has_calls(
        [
            call("user", replacement_text, speaker_name="未知"),
            call("assistant", "我剛剛沒有聽清楚，請再說一次。", update_existing=False),
        ]
    )
    mock_assistant._execute_llm_request.assert_not_called()
    mock_assistant._submit_coroutine.assert_called_once()

def test_execution_func_prefixes_llm_text_when_speaker_identified(mock_assistant):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = "hello"
    mock_assistant.speaker_recognizer.identify.return_value = "PersonB"
    mock_assistant._execute_llm_request = AsyncMock()
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.has_awaiting_sensitive_confirmation.return_value = False
    mock_assistant.schedule_manager.has_awaiting_report_offer.return_value = False
    mock_assistant.schedule_manager.pending_report_notice_for_recipient.return_value = None

    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)

    mock_assistant._execution_func(np.zeros(16000))

    mock_assistant._execute_llm_request.assert_called_once_with(
        "(系統提示: 這句話的說話者可能是 PersonB。)\nhello",
        llm_client=mock_assistant.llm_client,
        request_id=ANY,
        speaker_name="PersonB",
    )


def test_execution_func_starts_speaker_before_stt_and_joins_result(mock_assistant):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.runtime_selection = RuntimeSelection(
        RuntimeMode.V2_5,
        PipelineSettings(parallel_speaker=True),
    )
    speaker_future = MagicMock()
    speaker_future.result.return_value = "PersonB"
    mock_assistant._start_parallel_speaker_recognition = MagicMock(
        return_value=speaker_future
    )

    def transcribe(_audio):
        mock_assistant._start_parallel_speaker_recognition.assert_called_once()
        return "hello"

    mock_assistant.transcriber.transcribe.side_effect = transcribe
    mock_assistant._execute_llm_request = AsyncMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(MagicMock())
    mock_assistant.schedule_manager.has_awaiting_sensitive_confirmation.return_value = False
    mock_assistant.schedule_manager.has_awaiting_report_offer.return_value = False
    mock_assistant.schedule_manager.pending_report_notice_for_recipient.return_value = None

    mock_assistant._execution_func(np.zeros(16000))

    speaker_future.result.assert_called_once()
    mock_assistant._execute_llm_request.assert_called_once_with(
        "(系統提示: 這句話的說話者可能是 PersonB。)\nhello",
        llm_client=mock_assistant.llm_client,
        request_id=ANY,
        speaker_name="PersonB",
    )


def test_parallel_speaker_recognition_is_single_flight(mock_assistant):
    started = threading.Event()
    release = threading.Event()

    def identify(*_args, **_kwargs):
        started.set()
        assert release.wait(timeout=2.0)
        return "PersonB"

    mock_assistant._identify_speaker_for_utterance = identify
    first = mock_assistant._start_parallel_speaker_recognition(
        np.zeros(16000),
        "utterance-first",
    )
    try:
        assert started.wait(timeout=1.0)
        second = mock_assistant._start_parallel_speaker_recognition(
            np.zeros(16000),
            "utterance-second",
        )

        assert second is None
        assert mock_assistant._speaker_active_future is first
    finally:
        release.set()

    assert first.result(timeout=1.0) == "PersonB"


def test_close_speaker_tasks_does_not_wait_for_running_recognition(mock_assistant):
    running = Future()
    running.set_running_or_notify_cancel()
    mock_assistant._speaker_active_future = running

    mock_assistant._close_speaker_tasks()

    assert mock_assistant._speaker_tasks_closed is True
    assert mock_assistant._speaker_active_future is None
    assert running.running()


def test_parallel_speaker_thread_start_failure_clears_active_task(
    mock_assistant,
    mocker,
):
    worker = mocker.patch("core.assistant.threading.Thread").return_value
    worker.start.side_effect = RuntimeError("thread start failed")

    future = mock_assistant._start_parallel_speaker_recognition(
        np.zeros(16000),
        "utterance-start-failure",
    )

    with pytest.raises(RuntimeError, match="thread start failed"):
        future.result()
    assert mock_assistant._speaker_active_future is None

def test_execution_func_prefixes_interrupt_notice_when_present(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = "hello"
    mock_assistant._execute_llm_request = AsyncMock()
    mocker.patch.object(
        mock_assistant,
        "_consume_pending_interrupt_notice",
        return_value="上一輪回覆在「你好」附近被打斷。",
    )

    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)

    mock_assistant._execution_func(np.zeros(16000))

    sent_text = mock_assistant._execute_llm_request.call_args.args[0]
    assert "(系統提示: 上一輪回覆在「你好」附近被打斷。)" in sent_text
    assert sent_text.endswith("hello")

def test_build_llm_text_combines_system_hints_in_uniform_format(mock_assistant):
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.has_awaiting_sensitive_confirmation.return_value = False
    mock_assistant.schedule_manager.has_awaiting_report_offer.return_value = False
    mock_assistant.schedule_manager.pending_report_notice_for_recipient.return_value = None
    llm_text = mock_assistant._build_llm_text(
        "hello",
        speaker_name="PersonB",
        interrupt_notice="上一輪回覆在「你好」附近被打斷。",
    )

    assert llm_text == (
        "(系統提示: 上一輪回覆在「你好」附近被打斷。)\n"
        "(系統提示: 這句話的說話者可能是 PersonB。)\n"
        "hello"
    )


def test_build_llm_text_only_offers_pending_report_until_requested(mock_assistant):
    manager = MagicMock()
    manager.has_awaiting_sensitive_confirmation.return_value = False
    manager.has_awaiting_report_offer.return_value = False
    manager.pending_report_notice_for_recipient.return_value = "PersonA 目前有 1 份待領取排程報告。"
    mock_assistant.schedule_manager = manager

    built = mock_assistant._build_llm_text("你好", "PersonA", request_id="req-offer")

    assert "待領取排程報告" in built
    assert "Report body" not in built
    manager.prepare_report_delivery_for_recipient.assert_not_called()
    manager.pending_report_notice_for_recipient.assert_called_once_with(
        "PersonA",
        limit=2,
        request_id="req-offer",
    )


def test_build_llm_text_injects_report_body_after_explicit_request(mock_assistant):
    manager = MagicMock()
    manager.has_awaiting_sensitive_confirmation.return_value = False
    manager.has_awaiting_report_offer.return_value = True
    manager.prepare_report_delivery_for_recipient.return_value = {
        "status": "updated",
        "reports": [
            {
                "report_id": "report_1",
                "title": "Daily summary",
                "body": "Report body",
                "sensitive": False,
            }
        ],
    }
    mock_assistant.schedule_manager = manager

    built = mock_assistant._build_llm_text("我要聽報告", "PersonA", request_id="req-deliver")

    assert "Report body" in built
    pending = mock_assistant._pending_report_delivery_by_request["req-deliver"]
    assert pending["report_ids"] == ["report_1"]
    assert pending["reports"] == [{"report_id": "report_1", "body": "Report body"}]
    assert pending["delivered_by"] == "PersonA"
    manager.pending_report_notice_for_recipient.assert_not_called()


def test_build_llm_text_requires_sensitive_confirmation_before_body(mock_assistant):
    manager = MagicMock()
    manager.has_awaiting_sensitive_confirmation.return_value = False
    manager.has_awaiting_report_offer.return_value = True
    manager.prepare_report_delivery_for_recipient.return_value = {
        "status": "needs_confirmation",
        "message_for_user": "這是一份敏感排程報告，請先確認是否現在要聽內容。",
    }
    mock_assistant.schedule_manager = manager

    built = mock_assistant._build_llm_text("我要聽報告", "PersonA", request_id="req-confirm")

    assert "敏感排程報告" in built
    assert "Report body" not in built
    assert "req-confirm" not in mock_assistant._pending_report_delivery_by_request


def test_deliver_pending_report_from_ui_marks_report_and_logs(mock_assistant, mocker):
    manager = MagicMock()
    manager.prepare_report_delivery_for_recipient.return_value = {
        "status": "updated",
        "reports": [
            {
                "report_id": "report_1",
                "title": "Daily report",
                "body": "Report body",
                "recipient": "PersonA",
            }
        ],
    }
    manager.mark_report_delivered.return_value = {"status": "updated"}
    mock_assistant.schedule_manager = manager
    mock_assistant.on_message = MagicMock()
    mock_assistant.on_schedule_changed = MagicMock()
    mocker.patch.object(mock_assistant, "_build_utterance_id", return_value="req-ui")
    log_event = mocker.patch("core.assistant.log_event")

    success, message = mock_assistant.deliver_pending_report_from_ui(
        recipient="PersonA",
        schedule_id="sched_1",
    )

    assert success is True
    assert message is None
    manager.prepare_report_delivery_for_recipient.assert_called_once_with(
        "PersonA",
        request_id="req-ui",
        schedule_id="sched_1",
        sensitive_confirmed=False,
    )
    manager.mark_report_delivered.assert_called_once_with(
        "report_1",
        delivered_by="PersonA",
        request_id="req-ui",
    )
    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "PersonA 的排程報告：Daily report\n\nReport body",
        update_existing=False,
    )
    mock_assistant.on_schedule_changed.assert_called_once()
    event_names = [event_call.args[2] for event_call in log_event.call_args_list]
    assert "schedule.ui_report_delivery_requested" in event_names
    assert "schedule.ui_report_delivery_rendered" in event_names
    assert "schedule.ui_report_delivery_marked" in event_names
    rendered_call = next(
        event_call
        for event_call in log_event.call_args_list
        if event_call.args[2] == "schedule.ui_report_delivery_rendered"
    )
    assert rendered_call.kwargs["request_id"] == "req-ui"
    assert rendered_call.kwargs["report_id"] == "report_1"
    assert rendered_call.kwargs["body_chars"] == len("Report body")
    assert "Report body" not in repr(log_event.call_args_list)


def test_deliver_pending_report_from_ui_reports_mark_failure(mock_assistant, mocker):
    manager = MagicMock()
    manager.prepare_report_delivery_for_recipient.return_value = {
        "status": "updated",
        "reports": [
            {
                "report_id": "report_1",
                "title": "Daily report",
                "body": "Report body",
                "recipient": "PersonA",
            }
        ],
    }
    manager.mark_report_delivered.return_value = {
        "status": "blocked",
        "message_for_user": "找不到這份待領取報告。",
        "errors": ["Pending report not found: report_1"],
    }
    mock_assistant.schedule_manager = manager
    mock_assistant.on_message = MagicMock()
    mock_assistant.on_schedule_changed = MagicMock()
    mocker.patch.object(mock_assistant, "_build_utterance_id", return_value="req-ui")
    log_event = mocker.patch("core.assistant.log_event")

    success, message = mock_assistant.deliver_pending_report_from_ui(
        recipient="PersonA",
        schedule_id="sched_1",
    )

    assert success is False
    assert message == "找不到這份待領取報告。"
    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "PersonA 的排程報告：Daily report\n\nReport body",
        update_existing=False,
    )
    mock_assistant.on_schedule_changed.assert_called_once()
    failed_call = next(
        event_call
        for event_call in log_event.call_args_list
        if event_call.args[2] == "schedule.ui_report_delivery_mark_failed"
    )
    assert failed_call.kwargs["request_id"] == "req-ui"
    assert failed_call.kwargs["report_id"] == "report_1"
    assert failed_call.kwargs["status"] == "blocked"


def test_interrupt_records_wake_word_context(mock_assistant):
    mock_assistant.sm.transition(State.SPEAKING)
    mock_assistant.state_context["current_llm_future"] = MagicMock()
    mock_assistant.audio_player.interrupt.return_value = PlaybackProgressSnapshot(
        status="playing",
        sentence_text="請先打開設定頁面",
        heard_text="請先打開",
        current_word="打開",
        remaining_text="設定頁面",
        played_samples=120,
        total_samples=240,
    )

    mock_assistant.interrupt(
        resume_collecting=True,
        source="wake_word",
        keyword="愛管家",
    )

    notice = mock_assistant._consume_pending_interrupt_notice()
    assert "愛管家" in notice
    assert "請先打開設定頁面" in notice

@pytest.mark.asyncio
async def test_execute_llm_request_flow(mock_assistant, mocker):
    """BUG-3: delayed SPEAKING state up until first chunker sentence."""
    mock_assistant.sm.transition(State.SENDING)
    async def mock_stream(prompt):
        yield "token1"
        yield "token2"
    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.llm_client.cancel = AsyncMock()


    mock_assistant.chunker.add_token.side_effect = [["sentence1"], ["sentence2"]]
    mock_assistant.chunker.flush.return_value = ["sentence3"]

    type(mock_assistant.audio_player).is_playing = mocker.PropertyMock(side_effect=[True, False])

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello")

    assert mock_assistant.sm.current_state == State.HOT_LISTEN


@pytest.mark.asyncio
@pytest.mark.parametrize("voice_output", [True, False])
async def test_text_chat_routes_progress_to_ui_and_only_speaks_it_with_voice_output(mock_assistant, voice_output):
    note = "嗯... 我先查一下。"
    finished = asyncio.Event()
    ready_for_final = asyncio.Event()

    class StreamClient:
        async def send_message_with_progress(self, prompt):
            assert "嗯..." not in prompt
            yield AgentProgress("note", "我先")
            yield AgentProgress("note", note, completed=True)
            if voice_output:
                await asyncio.wait_for(ready_for_final.wait(), 2)
            yield "答案。"

    async def synthesize(text, signal, **kwargs):
        try:
            assert text == note
            yield PlaybackChunk(np.ones(16, dtype=np.int16))
            ready_for_final.set()
            await asyncio.Event().wait()
        finally:
            finished.set()

    async def final_worker(q):
        while (sentence := await q.get()) is not None:
            assert sentence == "答案。"
            pcm = mock_assistant.audio_player.play.call_args.args[0]
            assert pcm.cancel_signal.is_set()

    mock_assistant.voice_output_enabled = voice_output
    mock_assistant.output_muted = False
    mock_assistant.audio_player.is_playing = False
    mock_assistant.tts_engine.synthesize_stream = synthesize
    mock_assistant._tts_worker = final_worker
    mock_assistant.chunker.add_token.return_value = ["答案。"]
    mock_assistant.chunker.flush.return_value = []
    messages, progress = MagicMock(), MagicMock()
    mock_assistant.set_callbacks(None, messages, progress_callback=progress)

    await mock_assistant._execute_text_llm_request("問題", llm_client=StreamClient())

    updates = [args.args[1] for args in progress.call_args_list]
    assert updates == [AgentProgress("note", "嗯... 我先"), AgentProgress("note", note, True), None]
    assert all(args.args[1] == "答案。" for args in messages.call_args_list)
    assert messages.call_count > 0
    assert finished.is_set() == voice_output
    assert mock_assistant.audio_player.play.call_count == int(voice_output)


@pytest.mark.asyncio
async def test_execute_llm_request_marks_injected_report_delivered_on_success(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def mock_stream(prompt):
        yield "已交付報告：Report body"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.chunker.add_token.return_value = []
    mock_assistant.chunker.flush.return_value = []
    mock_assistant.audio_player.is_playing = False
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.mark_report_delivered.return_value = {"status": "updated"}
    mock_assistant.on_schedule_changed = MagicMock()
    mock_assistant._pending_report_delivery_by_request["req-report"] = {
        "reports": [{"report_id": "report_1", "body": "Report body"}],
        "report_ids": ["report_1"],
        "delivered_by": "PersonA",
    }
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request(
        "hello",
        request_id="req-report",
        speaker_name="PersonA",
    )

    mock_assistant.schedule_manager.mark_report_delivered.assert_called_once_with(
        "report_1",
        delivered_by="PersonA",
        request_id="req-report",
    )
    mock_assistant.on_schedule_changed.assert_called_once()
    assert "req-report" not in mock_assistant._pending_report_delivery_by_request


@pytest.mark.asyncio
async def test_execute_llm_request_does_not_mark_delivered_when_body_missing(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def mock_stream(prompt):
        yield "我知道你要聽報告，但這裡沒有內容。"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.chunker.add_token.return_value = []
    mock_assistant.chunker.flush.return_value = []
    mock_assistant.audio_player.is_playing = False
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.on_schedule_changed = MagicMock()
    mock_assistant._pending_report_delivery_by_request["req-report"] = {
        "reports": [{"report_id": "report_1", "body": "Report body"}],
        "report_ids": ["report_1"],
        "delivered_by": "PersonA",
    }
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request(
        "hello",
        request_id="req-report",
        speaker_name="PersonA",
    )

    mock_assistant.schedule_manager.mark_report_delivered.assert_not_called()
    mock_assistant.on_schedule_changed.assert_not_called()
    assert "req-report" not in mock_assistant._pending_report_delivery_by_request


@pytest.mark.asyncio
async def test_execute_llm_request_enters_speaking_when_flush_produces_first_sentence(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def mock_stream(prompt):
        yield "token1"
        yield "token2"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.chunker.add_token.side_effect = [[], []]
    mock_assistant.chunker.flush.return_value = ["final sentence"]
    mock_assistant.audio_player.is_playing = False
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)
    spy_update = mocker.spy(mock_assistant, "_update_state")

    await mock_assistant._execute_llm_request("hello")

    assert any(call.args == (State.SPEAKING,) for call in spy_update.call_args_list)
    assert mock_assistant.sm.current_state == State.HOT_LISTEN

@pytest.mark.asyncio
async def test_execute_llm_request_stays_idle_when_hot_listen_disabled(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def mock_stream(prompt):
        yield "token1"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    def config_get(section, key, default=None):
        if (section, key) == ("hot_listen", "enabled"):
            return False
        if (section, key) == ("hot_listen", "timeout_seconds"):
            return 8.0
        if (section, key) == ("llm", "response_timeout_seconds"):
            return 90.0
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.chunker.add_token.return_value = ["sentence1"]
    mock_assistant.chunker.flush.return_value = []
    mock_assistant.audio_player.is_playing = False
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello")

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

@pytest.mark.asyncio
async def test_execute_llm_request_interrupted_by_signal(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    async def mock_stream(prompt):
        yield "token1"
        mock_assistant.interrupt_signal.is_set.return_value = True
        yield "token2"
    mock_assistant.llm_client.send_message = mock_stream
    mock_assistant.llm_client.cancel = AsyncMock()
    mock_assistant.chunker.add_token.side_effect = [["sentence1"], ["sentence2"]]
    mock_assistant.audio_player.is_playing = False
    mock_assistant.interrupt_signal.is_set.side_effect = [False, False, True, True, True, True, True, True]

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello")

    assert mock_assistant.llm_client.cancel.called == True


@pytest.mark.asyncio
async def test_execute_llm_request_empty_after_state_change_is_interrupted(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.cancel = AsyncMock()
    mock_record_failure = mocker.patch.object(mock_assistant, "_record_llm_failure")
    mock_assistant._refresh_session_async = AsyncMock()
    mock_assistant.audio_player.is_playing = False

    async def stream_stopped_by_interrupt(_prompt):
        yield STREAM_ACTIVITY_KEEPALIVE
        mock_assistant.sm.transition(State.COLLECTING)

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = stream_stopped_by_interrupt
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello", request_id="req-interrupted")

    mock_record_failure.assert_not_called()
    mock_assistant._refresh_session_async.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_request_context_does_not_reset_new_request_state(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.state_context["current_request_generation"] = 2
    mock_assistant.on_message = MagicMock()
    mock_assistant.audio_player.is_playing = False

    async def old_response(_prompt):
        yield "old response"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = old_response
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)
    token = _REQUEST_CONTEXT_GENERATION.set(1)
    try:
        await mock_assistant._execute_llm_request("old", request_id="old-request")
    finally:
        _REQUEST_CONTEXT_GENERATION.reset(token)

    assert mock_assistant.sm.current_state == State.SENDING
    mock_assistant.on_message.assert_not_called()


@pytest.mark.asyncio
async def test_execute_llm_request_keepalive_does_not_switch_to_stream_idle_timeout(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.cancel = AsyncMock()
    log_event = mocker.patch("core.assistant.log_event")
    mock_assistant.on_message = MagicMock()
    queued_items = []
    first_token_states = []

    async def keepalive_then_response(_prompt):
        yield STREAM_ACTIVITY_KEEPALIVE
        yield "late"

    def next_timeout(first_token_received, **_kwargs):
        first_token_states.append(first_token_received)
        stage = "stream_idle" if first_token_received else "first_token"
        return stage, 1.0

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            queued_items.append(item)
            q.task_done()
            if item is None:
                break

    def config_get(section, key, default=None):
        values = {
            ("llm", "response_timeout_seconds"): 90.0,
            ("hot_listen", "enabled"): True,
            ("hot_listen", "timeout_seconds"): 8.0,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.llm_client.send_message = keepalive_then_response
    mock_assistant.chunker.add_token.return_value = ["late"]
    mock_assistant.chunker.flush.return_value = []
    mock_assistant.audio_player.is_playing = False
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)
    mocker.patch.object(mock_assistant, "_next_llm_stream_timeout", side_effect=next_timeout)

    await mock_assistant._execute_llm_request("hello")

    timeout_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.timeout"]
    assert timeout_calls == []
    assert first_token_states == [False, False, True]
    assert queued_items == ["late", None]
    assert mock_assistant.on_message.call_args_list[-1] == call("assistant", "late")


@pytest.mark.parametrize("first_token_received, expected", [
    (False, ("first_token", 19.0)),
    (True, ("stream_idle", 29.0)),
])
def test_actual_backend_progress_renews_stage_and_response_deadlines(
    mock_assistant, mocker, first_token_received, expected
):
    values = {
        ("llm", "response_timeout_seconds"): 120.0,
        ("llm", "first_token_timeout_seconds"): 20.0,
        ("llm", "stream_idle_timeout_seconds"): 30.0,
    }
    mocker.patch("core.assistant.config.get", side_effect=lambda section, key, default=None:
                 values.get((section, key), default))
    mocker.patch("core.assistant.time.monotonic", return_value=1000.0)
    assert mock_assistant._next_llm_stream_timeout(
        first_token_received, request_started_at=100.0, last_content_at=110.0,
        backend_progress_at=999.0,
    ) == expected
    # Once actual progress stops, the idle budget still expires.
    assert mock_assistant._next_llm_stream_timeout(
        first_token_received, request_started_at=100.0, last_content_at=110.0,
        backend_progress_at=150.0,
    )[1] == 0.0


@pytest.mark.asyncio
async def test_execute_llm_request_actual_progress_outlives_response_deadline(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.cancel = AsyncMock()
    mock_assistant.llm_client.last_backend_progress_at = None
    mock_assistant.on_message = MagicMock()
    mock_assistant.audio_player.is_playing = False
    log_event = mocker.patch("core.assistant.log_event")

    async def work_then_response(_prompt):
        for _ in range(8):
            mock_assistant.llm_client.last_backend_progress_at = time.monotonic()
            yield STREAM_ACTIVITY_KEEPALIVE
            await asyncio.sleep(0.02)
        yield "finished"

    async def tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                return

    values = {
        ("llm", "response_timeout_seconds"): 0.08,
        ("llm", "first_token_timeout_seconds"): 0.06,
        ("llm", "stream_idle_timeout_seconds"): 0.06,
        ("hot_listen", "enabled"): False,
    }
    mocker.patch("core.assistant.config.get", side_effect=lambda section, key, default=None:
                 values.get((section, key), default))
    mock_assistant.llm_client.send_message = work_then_response
    mock_assistant.chunker.add_token.return_value = ["finished"]
    mock_assistant.chunker.flush.return_value = []
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=tts_worker)
    await mock_assistant._execute_llm_request("work")
    assert not [c for c in log_event.call_args_list if c.args[2] == "llm.timeout"]
    mock_assistant.llm_client.cancel.assert_not_awaited()
    assert mock_assistant.on_message.call_args_list[-1] == call("assistant", "finished")


def test_next_llm_stream_timeout_uses_controlled_stage_deadlines(mock_assistant, mocker):
    def config_get(section, key, default=None):
        values = {
            ("llm", "response_timeout_seconds"): 120.0,
            ("llm", "first_token_timeout_seconds"): 20.0,
            ("llm", "stream_idle_timeout_seconds"): 30.0,
        }
        return values.get((section, key), default)

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mocker.patch("core.assistant.time.monotonic", return_value=110.0)

    assert mock_assistant._next_llm_stream_timeout(
        False,
        request_started_at=100.0,
        last_content_at=None,
    ) == ("first_token", 10.0)
    assert mock_assistant._next_llm_stream_timeout(
        True,
        request_started_at=100.0,
        last_content_at=105.0,
    ) == ("stream_idle", 25.0)
    assert mock_assistant._next_llm_stream_timeout(
        True,
        request_started_at=0.0,
        last_content_at=109.0,
    ) == ("response", 10.0)


@pytest.mark.asyncio
async def test_execute_llm_request_keepalive_does_not_extend_first_token_deadline(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.cancel = AsyncMock()
    log_event = mocker.patch("core.assistant.log_event")
    mock_assistant.audio_player.is_playing = False

    async def keepalive_forever(_prompt):
        while True:
            yield STREAM_ACTIVITY_KEEPALIVE
            await asyncio.sleep(0.02)

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    def config_get(section, key, default=None):
        values = {
            ("llm", "response_timeout_seconds"): 1.0,
            ("llm", "first_token_timeout_seconds"): 0.03,
            ("llm", "stream_idle_timeout_seconds"): 1.0,
            ("hot_listen", "enabled"): False,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.llm_client.send_message = keepalive_forever
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello", request_id="req-first-token-timeout")

    timeout_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.timeout"]
    assert len(timeout_calls) == 1
    assert timeout_calls[0].kwargs["stage"] == "first_token"
    mock_assistant.llm_client.cancel.assert_awaited()

@pytest.mark.asyncio
async def test_execute_llm_request_cancel(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.send_message.side_effect = asyncio.CancelledError()
    async def mock_tts_worker(q): pass
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    with pytest.raises(asyncio.CancelledError):
        await mock_assistant._execute_llm_request("hello")

@pytest.mark.asyncio
async def test_execute_llm_request_exception(mock_assistant, mocker):
    """BUG-12 fix: when Exception happens in LLM request, assistant should reset to IDLE_LISTEN."""
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.send_message.side_effect = Exception("error")
    mock_assistant.audio_player.is_playing = False

    async def mock_tts_worker(q): pass
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello")
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

@pytest.mark.asyncio
async def test_execute_llm_request_exception_records_failure_and_refreshes_session(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def boom(_prompt):
        raise RuntimeError("boom")
        yield ""

    mock_assistant.llm_client.send_message = boom
    mock_assistant._refresh_session_async = AsyncMock()
    mock_assistant.audio_player.is_playing = False
    mock_record_failure = mocker.patch.object(mock_assistant, "_record_llm_failure")

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            q.task_done()
            if item is None:
                break

    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello", request_id="req-1")

    mock_record_failure.assert_called_once_with(
        mode="voice",
        reason="exception:RuntimeError",
        request_id="req-1",
    )
    mock_assistant._refresh_session_async.assert_awaited_once()


@pytest.mark.asyncio
async def test_execute_llm_request_backend_error_output_records_failure_without_speaking_raw_error(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)

    async def backend_error(_prompt):
        yield "Error: failed to send message: trajectory not found: stale-session"

    queued_items = []

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            queued_items.append(item)
            q.task_done()
            if item is None:
                break

    mock_assistant.llm_client.send_message = backend_error
    mock_assistant._refresh_session_async = AsyncMock()
    mock_assistant.on_message = MagicMock()
    mock_assistant.audio_player.is_playing = False
    mock_record_failure = mocker.patch.object(mock_assistant, "_record_llm_failure")
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello", request_id="req-backend-error")

    mock_record_failure.assert_called_once_with(
        mode="voice",
        reason="backend_error_output:client_error_text",
        request_id="req-backend-error",
    )
    mock_assistant._refresh_session_async.assert_awaited_once()
    mock_assistant.chunker.add_token.assert_not_called()
    assert queued_items == ["抱歉，AI 後端目前連線不穩，請稍後再試一次。", None]
    assert all(
        "trajectory not found" not in call_args.args[1]
        for call_args in mock_assistant.on_message.call_args_list
    )


@pytest.mark.asyncio
async def test_execute_llm_request_timeout_uses_stream_idle_stage_and_skips_completed_log(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.llm_client.cancel = AsyncMock()
    log_event = mocker.patch("core.assistant.log_event")
    mock_assistant.on_message = MagicMock()
    queued_items = []

    async def slow_stream(_prompt):
        yield "partial"
        await asyncio.sleep(0.05)
        yield "late"

    async def mock_tts_worker(q):
        while True:
            item = await q.get()
            queued_items.append(item)
            q.task_done()
            if item is None:
                break

    def config_get(section, key, default=None):
        values = {
            ("llm", "response_timeout_seconds"): 90.0,
            ("llm", "first_token_timeout_seconds"): 90.0,
            ("llm", "stream_idle_timeout_seconds"): 0.001,
            ("hot_listen", "enabled"): True,
            ("hot_listen", "timeout_seconds"): 8.0,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.llm_client.send_message = slow_stream
    mock_assistant.chunker.add_token.return_value = []
    mock_assistant.chunker.flush.return_value = ["partial"]
    mock_assistant.audio_player.is_playing = False
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=mock_tts_worker)

    await mock_assistant._execute_llm_request("hello")

    timeout_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.timeout"]
    completed_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.completed"]
    assert timeout_calls[0].kwargs["stage"] == "stream_idle"
    assert completed_calls == []
    assert queued_items == ["partial", "我剛剛回覆到一半中斷了，請再試一次。", None]
    assert mock_assistant.on_message.call_args_list[-1] == call(
        "assistant",
        "partial\n\n我剛剛回覆到一半中斷了，請再試一次。",
    )

def test_send_text_message_rejected_while_busy(mock_assistant):
    mock_future = MagicMock()
    mock_future.done.return_value = False
    mock_assistant.state_context["current_llm_future"] = mock_future

    accepted, reason = mock_assistant.send_text_message("hello")

    assert accepted is False
    assert reason == "busy"

def test_send_text_message_rejects_empty(mock_assistant):
    accepted, reason = mock_assistant.send_text_message("   ")

    assert accepted is False
    assert reason == "empty"

def test_send_text_message_rejects_when_loop_unavailable(mock_assistant):
    mock_assistant.async_loop = None

    accepted, reason = mock_assistant.send_text_message("hello")

    assert accepted is False
    assert reason == "unavailable"

def test_send_text_message_skips_when_llm_circuit_is_open(mock_assistant):
    mock_assistant._llm_circuit_open_until = time.monotonic() + 30
    mock_assistant.on_message = MagicMock()
    mock_assistant._submit_request = MagicMock()

    accepted, reason = mock_assistant.send_text_message("hello")

    assert accepted is True
    assert reason is None
    mock_assistant._submit_request.assert_not_called()
    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "我現在連不上語言模型，先不讓你一直等，請稍後再試一次。",
        update_existing=False,
    )

def test_send_text_message_registers_request(mock_assistant):
    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)
    accepted, reason = mock_assistant.send_text_message("hello")

    assert accepted is True
    assert reason is None
    assert mock_assistant.state_context["current_llm_future"] is future
    assert mock_assistant.state_context["current_llm_client"] is mock_assistant.llm_client
    mock_assistant._submit_coroutine.assert_called_once()

def test_send_text_message_clears_interrupt_signal_before_submit(mock_assistant):
    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)

    accepted, reason = mock_assistant.send_text_message("hello")

    assert accepted is True
    assert reason is None
    mock_assistant.interrupt_signal.clear.assert_called_once()


@pytest.mark.asyncio
async def test_speak_standalone_clears_stale_interrupt_signal(mock_assistant):
    signal = asyncio.Event()
    signal.set()
    mock_assistant.interrupt_signal = signal
    mock_assistant.audio_player.is_playing = False

    async def fake_speak(text, audio_player, interrupt_signal):
        assert text == "我剛剛沒有聽清楚，請再說一次。"
        assert interrupt_signal is signal
        assert not interrupt_signal.is_set()

    mock_assistant.tts_engine.speak_stream = AsyncMock(side_effect=fake_speak)

    await mock_assistant._speak_standalone_message_async(
        "我剛剛沒有聽清楚，請再說一次。",
        target_state=State.IDLE_LISTEN,
    )

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    assert not signal.is_set()


def test_perception_loop_interrupt_during_speaking(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SPEAKING)
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]

    def stop_loop(*args):
        mock_assistant.running = False
        return "愛管家"
    mock_assistant.wake_word.detect.side_effect = stop_loop

    spy_interrupt = mocker.spy(mock_assistant, "interrupt")

    mock_assistant._perception_loop()
    assert mock_assistant.sm.current_state == State.COLLECTING
    mock_assistant.audio_player.interrupt.assert_called()
    spy_interrupt.assert_called_once_with(
        resume_collecting=True,
        source="wake_word",
        keyword="愛管家",
    )

def test_perception_loop_suppresses_wake_word_interrupt_during_sending_grace(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant._active_request_started_at = time.monotonic()
    mock_assistant._active_request_first_token_received = False
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]

    def stop_loop(*args):
        mock_assistant.running = False
        return "愛管家"

    mock_assistant.wake_word.detect.side_effect = stop_loop
    spy_interrupt = mocker.spy(mock_assistant, "interrupt")

    mock_assistant._perception_loop()

    spy_interrupt.assert_not_called()
    mock_assistant.sentence_builder.add_chunk.assert_called()
    assert mock_assistant.sm.current_state == State.SENDING

def test_run_async_loop(mock_assistant, mocker):
    loop = MagicMock()
    mock_assistant.async_loop = loop

    with patch("asyncio.set_event_loop") as mock_set:
        with patch("asyncio.Event") as mock_event:
            loop.run_forever.side_effect = lambda: None
            mock_assistant._run_async_loop()
            mock_set.assert_called_with(loop)
            assert mock_assistant.interrupt_signal is not None

def test_execution_func_exception(mock_assistant, mocker):
    mock_assistant.sm.transition(State.SENDING)
    mock_assistant.transcriber.transcribe.return_value = "hello"

    def submit_raises(coro):
        coro.close()
        raise Exception("async error")

    with patch.object(mock_assistant, "_submit_coroutine", side_effect=submit_raises):
        mock_assistant._execution_func(np.zeros(16000))
        assert mock_assistant.sm.current_state == State.IDLE_LISTEN

def test_start_execution_thread(mock_assistant, mocker):
    with patch("threading.Thread") as mock_thread:
        mock_assistant._start_execution_thread(np.zeros(16000))
        mock_thread.assert_called_once()
        mock_thread.return_value.start.assert_called_once()

def test_update_state_with_session_timeout(mock_assistant, mocker):
    mock_assistant.last_session_activity_time = time.monotonic() - 600
    mock_assistant.sm.transition(State.IDLE_LISTEN)

    mocker.patch.object(mock_assistant, "_refresh_session")
    mock_assistant._update_state(State.COLLECTING)
    mock_assistant._refresh_session.assert_called_once()

def test_update_state_uses_session_activity_for_timeout(mock_assistant, mocker):
    mock_assistant.last_interaction_time = time.time() - 600
    mock_assistant.last_session_activity_time = time.monotonic()
    mock_assistant.sm.transition(State.IDLE_LISTEN)

    mocker.patch.object(mock_assistant, "_refresh_session")
    mock_assistant._update_state(State.COLLECTING)
    mock_assistant._refresh_session.assert_not_called()

def test_refresh_session(mock_assistant, mocker):
    def config_side_effect(*args, **kwargs):
        if args == ("llm", "active_backend"): return "codex_cli"
        if args == ("llm", "codex_cli"): return {}
        return MagicMock()

    mocker.patch("core.assistant.config.get", side_effect=config_side_effect)
    mocker.patch("core.assistant.config.set")

    mock_assistant.llm_client.refresh_session = AsyncMock()
    mock_assistant.async_loop = MagicMock()

    mock_assistant._refresh_session()
    mock_assistant._submit_coroutine.assert_called_once()


def test_refresh_session_skips_duplicate_while_refresh_is_in_progress(mock_assistant):
    mock_assistant.llm_client.refresh_session = AsyncMock()

    mock_assistant._refresh_session()
    mock_assistant._refresh_session()

    mock_assistant._submit_coroutine.assert_called_once()

@pytest.mark.asyncio
async def test_refresh_session_async_notifies_ui_after_success(mock_assistant, mocker):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, None, callback)
    mock_assistant.llm_client.refresh_session = AsyncMock(return_value=True)
    mocker.patch("core.assistant.config.get", side_effect=lambda section, key, default=None: "codex_cli" if (section, key) == ("llm", "active_backend") else default)

    refreshed = await mock_assistant._refresh_session_async()

    assert refreshed is True
    callback.assert_called_once_with()

@pytest.mark.asyncio
async def test_refresh_session_async_does_not_notify_ui_when_refresh_did_not_change_session(mock_assistant, mocker):
    callback = MagicMock()
    mock_assistant.set_callbacks(None, None, callback)
    mock_assistant.llm_client.refresh_session = AsyncMock(return_value=False)
    mocker.patch("core.assistant.config.get", side_effect=lambda section, key, default=None: "codex_cli" if (section, key) == ("llm", "active_backend") else default)

    refreshed = await mock_assistant._refresh_session_async()

    assert refreshed is False
    callback.assert_not_called()

def test_refresh_session_does_not_write_runtime_session_state(mock_assistant, mocker):
    def config_side_effect(*args, **kwargs):
        if args == ("llm", "active_backend"):
            return "codex_cli"
        if args == ("llm", "codex_cli"):
            return {"thread_id": "thread-old"}
        return MagicMock()

    mocker.patch("core.assistant.config.get", side_effect=config_side_effect)
    mock_set = mocker.patch("core.assistant.config.set")

    mock_assistant.llm_client.refresh_session = AsyncMock()
    mock_assistant.async_loop = MagicMock()

    mock_assistant._refresh_session()

    runtime_state_calls = [
        call_args for call_args in mock_set.call_args_list
        if call_args.args[:3] in {
            ("llm", "codex_cli", "thread_id"),
        }
    ]
    assert runtime_state_calls == []
    mock_assistant._submit_coroutine.assert_called_once()

def test_refresh_session_recreates_client_when_refresh_missing(mock_assistant, mocker):
    replacement = MagicMock(spec=BaseLLMClient)
    mocker.patch.object(mock_assistant, "_create_current_llm_client", return_value=replacement)
    mock_assistant.llm_client = MagicMock(spec=["aclose"])
    spy_close = mocker.spy(mock_assistant, "_close_llm_client")
    session_callback = MagicMock()
    mock_assistant.set_callbacks(None, None, session_callback)

    mock_assistant._refresh_session()

    assert mock_assistant.llm_client is replacement
    spy_close.assert_called_once()
    session_callback.assert_called_once_with()

def test_refresh_session_recreates_client_when_backend_uses_base_refresh(mock_assistant, mocker):
    class DummyClient(BaseLLMClient):
        async def send_message(self, text):
            if False:
                yield text

        async def cancel(self):
            return None

    replacement = MagicMock(spec=BaseLLMClient)
    mocker.patch.object(mock_assistant, "_create_current_llm_client", return_value=replacement)
    mock_assistant.llm_client = DummyClient()
    spy_close = mocker.spy(mock_assistant, "_close_llm_client")

    mock_assistant._refresh_session()

    assert mock_assistant.llm_client is replacement
    spy_close.assert_called_once()

def test_assistant_resolves_wake_word_paths_relative_to_app_dir(mocker):
    mocker.patch("core.assistant.AudioCapture")
    mocker.patch("core.assistant.AudioPlayer")
    mocker.patch("core.assistant.VoiceAssistant._create_voice_activity_detector")
    mocker.patch("core.assistant.BackgroundTranscriber")
    wake_word_cls = mocker.patch("core.assistant.WakeWordDetector")
    mocker.patch("core.assistant.SentenceBuilder")
    mocker.patch("core.assistant.create_llm_client")
    mocker.patch("core.assistant.SemanticChunker")
    mocker.patch("core.assistant.create_tts_engine")
    mocker.patch("core.assistant.WhisperAudioArchive")
    mocker.patch("core.speaker_recognizer.SpeakerRecognizer")

    def config_get(section, key, default=None):
        values = {
            ("audio", "input_sample_rate"): 16000,
            ("audio", "output_sample_rate"): 24000,
            ("audio", "input_block_size"): 512,
            ("audio", "output_block_size"): 512,
            ("vad", "threshold"): 0.5,
            ("vad", "min_silence_duration_ms"): 1500,
            ("vad", "speech_pad_ms"): 30,
            ("whisper", "model_size"): "tiny",
            ("whisper", "device"): "cpu",
            ("whisper", "compute_type"): "int8",
            ("whisper", "language"): "zh",
            ("whisper", "initial_prompt"): "",
            ("whisper_audio_archive", "enabled"): False,
            ("speaker_recognition", "enabled"): False,
            ("wake_word", "model_dir"): "models",
            ("semantic_chunker", "split_punctuation"): [],
            ("semantic_chunker", "also_split"): [],
            ("tts", "voice"): "test_voice",
            ("tts", "rate"): "+0%",
            ("tts", "volume"): "+0%",
            ("hot_listen", "enabled"): True,
            ("hot_listen", "timeout_seconds"): 8.0,
            ("llm", "active_backend"): "antigravity_cli",
            ("llm", "antigravity_cli"): {},
            ("llm", "codex_cli"): {},
            ("whiteboard", "enabled"): False,
        }
        return values.get((section, key), default)

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mocker.patch("asyncio.new_event_loop", return_value=MagicMock())

    assistant = VoiceAssistant()

    wake_kwargs = wake_word_cls.call_args.kwargs
    assert wake_kwargs["keywords_file"].endswith("ai_voice_assistant\\keywords.txt")
    assert wake_kwargs["model_dir"].endswith("ai_voice_assistant\\models")
    assert os.path.isabs(wake_kwargs["keywords_file"])
    assert os.path.isabs(wake_kwargs["model_dir"])

def test_set_voice_disabled_interrupts_collecting_and_resets_to_idle(mock_assistant, mocker):
    mock_assistant.sm.transition(State.COLLECTING)
    spy_interrupt = mocker.spy(mock_assistant, "interrupt")

    mock_assistant.set_voice_enabled(False)

    assert mock_assistant.voice_paused is True
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    spy_interrupt.assert_called_once_with()


def test_set_voice_enabled_leaves_idle_ready_state(mock_assistant):
    mock_assistant.voice_paused = True

    mock_assistant.set_voice_enabled(True)

    assert mock_assistant.voice_paused is False
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

def test_on_user_activity_ignored_when_voice_paused(mock_assistant):
    spy_mark_present = MagicMock(wraps=mock_assistant.presence_tracker.mark_present)
    mock_assistant.presence_tracker.mark_present = spy_mark_present
    mock_assistant.voice_paused = True

    triggered = mock_assistant.on_user_activity("keyboard")

    assert triggered is False
    spy_mark_present.assert_called_once_with("keyboard")
    mock_assistant._submit_coroutine.assert_not_called()

def test_apply_hot_listen_settings_disables_hot_listen_and_exits_state(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("hot_listen", "enabled"):
            return False
        if (section, key) == ("hot_listen", "timeout_seconds"):
            return 8.0
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.sm.transition(State.HOT_LISTEN)

    mock_assistant.apply_hot_listen_settings()

    assert mock_assistant.sm.hot_listen_timeout == 0.0
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN


def test_effective_hot_listen_timeout_clamps_unbounded_config(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("hot_listen", "enabled"):
            return True
        if (section, key) == ("hot_listen", "timeout_seconds"):
            return 10**80
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)

    mock_assistant.apply_hot_listen_settings()

    assert mock_assistant.sm.hot_listen_timeout == 60.0


def test_apply_heartbeat_settings_starts_scheduler_when_enabled(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("heartbeat", "enabled"):
            return True
        if (section, key) == ("heartbeat", "interval_minutes"):
            return 15
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant.heartbeat.is_enabled = False

    mock_assistant.apply_heartbeat_settings()

    assert mock_assistant.heartbeat.interval_seconds == 900.0
    mock_assistant.heartbeat.start.assert_called_once_with(mock_assistant.async_loop)
    mock_assistant.heartbeat.stop.assert_not_called()


def test_apply_heartbeat_settings_stops_scheduler_when_disabled(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("heartbeat", "enabled"):
            return False
        if (section, key) == ("heartbeat", "interval_minutes"):
            return 10
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    mock_assistant._request_heartbeat_cancel = MagicMock(return_value=True)
    mock_assistant.heartbeat.is_enabled = True

    mock_assistant.apply_heartbeat_settings()

    mock_assistant._request_heartbeat_cancel.assert_called_once()
    mock_assistant.heartbeat.stop.assert_called_once_with(mock_assistant.async_loop)
    mock_assistant.heartbeat.start.assert_not_called()


@pytest.mark.parametrize("method_name,section", [
    ("_schedule_enabled", "schedule"),
    ("_presence_enabled", "presence_detection"),
    ("_heartbeat_enabled", "heartbeat"),
    ("_hot_listen_enabled", "hot_listen"),
])
def test_feature_enabled_helpers_parse_string_false(method_name, section, mocker):
    def config_get(config_section, key, default=None):
        if (config_section, key) == (section, "enabled"):
            return "false"
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    assistant = object.__new__(VoiceAssistant)

    assert getattr(assistant, method_name)() is False


def test_heartbeat_active_window_is_daytime_only(mock_assistant):
    assert VoiceAssistant._heartbeat_within_active_window(datetime(2026, 4, 20, 8, 0, 0))
    assert VoiceAssistant._heartbeat_within_active_window(datetime(2026, 4, 20, 20, 59, 59))
    assert not VoiceAssistant._heartbeat_within_active_window(datetime(2026, 4, 20, 7, 59, 59))
    assert not VoiceAssistant._heartbeat_within_active_window(datetime(2026, 4, 20, 21, 0, 0))

def test_begin_manual_capture_transitions_to_collecting(mock_assistant):
    started = mock_assistant.begin_manual_capture()

    assert started is True
    assert mock_assistant.sm.current_state == State.COLLECTING
    assert mock_assistant._collecting_started_at > 0
    assert mock_assistant.is_vad_speaking is False
    mock_assistant.sentence_builder.reset.assert_called_once_with(clear_pre_roll=True)
    mock_assistant.vad.reset_states.assert_called_once()

def test_begin_manual_capture_rejected_when_voice_paused(mock_assistant):
    mock_assistant.voice_paused = True

    started = mock_assistant.begin_manual_capture()

    assert started is False
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN

def test_update_vad_min_silence_resets_sentence_collection(mock_assistant):
    mock_assistant.update_vad_min_silence(600)

    mock_assistant.vad.update_min_silence_duration.assert_called_once_with(600)
    mock_assistant.sentence_builder.reset.assert_called()
    assert mock_assistant.is_vad_speaking is False

def test_update_tts_settings_delegates_to_engine(mock_assistant):
    mock_assistant.update_tts_settings(rate="+20%", volume="+10%")

    mock_assistant.tts_engine.update_settings.assert_called_once_with(
        voice=None,
        rate="+20%",
        volume="+10%",
    )

def test_on_user_activity_ignored_when_not_idle(mock_assistant):
    mock_assistant.sm.transition(State.HOT_LISTEN)

    triggered = mock_assistant.on_user_activity("keyboard")

    assert triggered is False
    mock_assistant._submit_coroutine.assert_not_called()

def test_on_user_activity_ignored_when_hot_listen_disabled(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("hot_listen", "enabled"):
            return False
        if (section, key) == ("user_activity_prompt", "enabled"):
            return True
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)

    triggered = mock_assistant.on_user_activity("keyboard")

    assert triggered is False
    mock_assistant._submit_coroutine.assert_not_called()


def test_on_user_activity_marks_presence_when_prompt_disabled(mock_assistant, mocker):
    def config_get(section, key, default=None):
        if (section, key) == ("user_activity_prompt", "enabled"):
            return False
        if (section, key) == ("presence_detection", "input_triggers_presence"):
            return True
        if (section, key) == ("hot_listen", "enabled"):
            return True
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)
    spy_mark_present = MagicMock(wraps=mock_assistant.presence_tracker.mark_present)
    mock_assistant.presence_tracker.mark_present = spy_mark_present

    triggered = mock_assistant.on_user_activity("keyboard")

    assert triggered is False
    spy_mark_present.assert_called_once_with("keyboard")
    mock_assistant._submit_coroutine.assert_not_called()

def test_on_user_activity_registers_local_prompt(mock_assistant, mocker):
    mocker.patch(
        "core.assistant.config.get",
        side_effect=lambda *args, **kwargs: (
            True if args == ("user_activity_prompt", "enabled") else
            "請問有甚麼事嗎？" if args == ("user_activity_prompt", "text") else
            8.0 if "timeout" in str(args) else
            MagicMock()
        ),
    )
    submitted = []

    def capture_submit(coro):
        submitted.append(coro)
        coro.close()
        return MagicMock()

    mock_assistant._submit_coroutine = MagicMock(side_effect=capture_submit)

    triggered = mock_assistant.on_user_activity("keyboard")

    assert triggered is True
    assert mock_assistant.user_activity_prompt_active is True
    mock_assistant._submit_coroutine.assert_called_once()
    assert submitted


def test_can_change_backend_returns_false_during_heartbeat(mock_assistant):
    mock_assistant._heartbeat_active = True

    assert mock_assistant.can_change_backend() is False


def test_perception_loop_marks_presence_on_vad_start(mock_assistant):
    spy_mark_present = MagicMock(wraps=mock_assistant.presence_tracker.mark_present)
    mock_assistant.presence_tracker.mark_present = spy_mark_present
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    audio_queue.get.side_effect = [np.zeros(512, dtype=np.int16), queue.Empty()]
    mock_assistant.vad.process_chunk.side_effect = [{"start": True}]
    mock_assistant.wake_word.detect.side_effect = lambda *_args: setattr(mock_assistant, "running", False)
    mock_assistant.sentence_builder.add_chunk.return_value = None

    mock_assistant._perception_loop()

    spy_mark_present.assert_called_once_with("audio")


def test_update_state_hot_listen_starts_audio_guard_and_clears_queue(mock_assistant):
    audio_queue = queue.Queue()
    audio_queue.put(np.zeros(512, dtype=np.int16))
    audio_queue.put(np.ones(512, dtype=np.int16))
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.sentence_builder.reset.reset_mock()
    mock_assistant.vad.reset_states.reset_mock()

    mock_assistant._update_state(State.HOT_LISTEN)

    assert mock_assistant.sm.current_state == State.HOT_LISTEN
    assert audio_queue.empty()
    assert mock_assistant._audio_input_guard_active() is True
    mock_assistant.sentence_builder.reset.assert_called_once_with(clear_pre_roll=True)
    mock_assistant.vad.reset_states.assert_called_once()


def test_perception_loop_discards_audio_during_input_guard(mock_assistant):
    audio_queue = MagicMock()
    mock_assistant.capture.get_audio_queue.return_value = audio_queue
    mock_assistant.running = True
    mock_assistant._ignore_audio_until = time.monotonic() + 10.0

    def return_guarded_chunk(*args, **kwargs):
        mock_assistant.running = False
        return np.zeros(512, dtype=np.int16)

    audio_queue.get.side_effect = return_guarded_chunk

    mock_assistant._perception_loop()

    mock_assistant.vad.process_chunk.assert_not_called()
    mock_assistant.wake_word.detect.assert_not_called()
    mock_assistant.sentence_builder.add_chunk.assert_not_called()


def test_parse_heartbeat_response_truncates_long_speech(mock_assistant):
    action, spoken_text = mock_assistant._parse_heartbeat_response("a" * 240)

    assert action == "speak"
    assert len(spoken_text) == 200
    assert spoken_text.endswith("…")


@pytest.mark.asyncio
async def test_submit_request_preempts_active_heartbeat(mock_assistant):
    mock_assistant._submit_coroutine = lambda coro: asyncio.create_task(coro)
    mock_assistant._heartbeat_active = True
    mock_assistant._heartbeat_cancel_event = asyncio.Event()

    async def release_heartbeat():
        await asyncio.sleep(0.01)
        mock_assistant._heartbeat_active = False

    asyncio.create_task(release_heartbeat())

    future = mock_assistant._submit_request(asyncio.sleep(0), mock_assistant.llm_client)
    await future

    assert mock_assistant._heartbeat_cancel_event.is_set()
    assert mock_assistant._heartbeat_cancel_reason == "preempted"
    mock_assistant.llm_client.cancel.assert_awaited()


@pytest.mark.asyncio
async def test_heartbeat_skipped_when_not_idle(mock_assistant):
    mock_assistant.running = True
    mock_assistant.sm.transition(State.HOT_LISTEN)
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.llm_client.send_message.assert_not_called()
    mock_assistant.on_message.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_skipped_outside_active_hours(mock_assistant, mocker):
    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock()
    mocker.patch.object(
        mock_assistant,
        "_heartbeat_within_active_window",
        return_value=False,
    )

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.llm_client.send_message.assert_not_called()
    mock_assistant.on_message.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_skipped_when_circuit_open(mock_assistant):
    mock_assistant.running = True
    mock_assistant._llm_circuit_open_until = time.monotonic() + 30
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.llm_client.send_message.assert_not_called()
    mock_assistant.on_message.assert_not_called()


@pytest.mark.asyncio
async def test_schedule_poller_executes_due_schedule_without_generic_heartbeat(mock_assistant):
    claim = {
        "schedule_id": "sched_1",
        "claim_id": "claim_1",
        "schedule": {"title": "Water", "report": {"required": False}},
    }
    mock_assistant.running = True
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.claim_due_job.return_value = claim
    mock_assistant._execute_scheduled_job_request = AsyncMock()
    mock_assistant._execute_heartbeat_request = AsyncMock()

    await mock_assistant._on_schedule_poll()

    mock_assistant.schedule_manager.claim_due_job.assert_called_once()
    mock_assistant._execute_scheduled_job_request.assert_awaited_once()
    mock_assistant._execute_heartbeat_request.assert_not_awaited()


@pytest.mark.asyncio
async def test_heartbeat_runs_generic_when_no_due_schedule(mock_assistant):
    mock_assistant.running = True
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.claim_due_job.return_value = None
    mock_assistant._execute_scheduled_job_request = AsyncMock()
    mock_assistant._execute_heartbeat_request = AsyncMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.schedule_manager.claim_due_job.assert_not_called()
    mock_assistant._execute_heartbeat_request.assert_awaited_once()
    mock_assistant._execute_scheduled_job_request.assert_not_awaited()


@pytest.mark.asyncio
async def test_scheduled_report_creates_pending_notice_without_speaking_body(mock_assistant):
    async def gen():
        yield "Report body"

    claim = {
        "schedule_id": "sched_1",
        "claim_id": "claim_1",
        "schedule": {
            "title": "Daily report",
            "task_prompt": "Summarize progress.",
            "report": {"required": True, "recipient": "PersonA", "sensitive": False},
        },
    }
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant.schedule_manager = MagicMock()
    mock_assistant.schedule_manager.complete_claim.return_value = {"report_id": "report_1"}
    mock_assistant.on_message = MagicMock()
    mock_assistant._speak_standalone_message_async = AsyncMock()

    await mock_assistant._execute_scheduled_job_request("hb-schedule", claim)

    complete_kwargs = mock_assistant.schedule_manager.complete_claim.call_args.kwargs
    assert complete_kwargs["status"] == "completed"
    assert complete_kwargs["response_text"] == "Report body"
    mock_assistant.on_message.assert_called_once()
    assert "Report body" not in mock_assistant.on_message.call_args.args[1]
    mock_assistant._speak_standalone_message_async.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_nop_has_no_side_effects(mock_assistant):
    async def gen():
        yield "[HEARTBEAT_NOP]"

    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant._speak_standalone_message_async = AsyncMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.on_message.assert_not_called()
    mock_assistant._speak_standalone_message_async.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_nop_does_not_update_last_interaction_time(mock_assistant):
    async def gen():
        yield "[HEARTBEAT_NOP]"

    mock_assistant.running = True
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant._refresh_session_async = AsyncMock()
    previous_interaction_time = time.time() - 600
    mock_assistant.last_interaction_time = previous_interaction_time

    await mock_assistant._on_heartbeat_fire()

    assert mock_assistant.last_interaction_time == previous_interaction_time
    assert mock_assistant._heartbeat_consecutive_nop_count == 1


@pytest.mark.asyncio
async def test_heartbeat_refreshes_session_after_three_consecutive_nops(mock_assistant):
    async def gen():
        yield "[HEARTBEAT_NOP]"

    mock_assistant.running = True
    mock_assistant.llm_client.send_message = MagicMock(side_effect=[gen(), gen(), gen()])
    mock_assistant._refresh_session_async = AsyncMock()

    await mock_assistant._on_heartbeat_fire()
    await mock_assistant._on_heartbeat_fire()
    await mock_assistant._on_heartbeat_fire()

    mock_assistant._refresh_session_async.assert_awaited_once()
    assert mock_assistant._heartbeat_consecutive_nop_count == 0


@pytest.mark.asyncio
async def test_heartbeat_speak_downgrades_to_ui_without_presence(mock_assistant):
    async def gen():
        yield "記得喝水。"

    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant.presence_tracker.is_present = MagicMock(return_value=False)
    mock_assistant._speak_standalone_message_async = AsyncMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "記得喝水。",
        update_existing=False,
    )
    mock_assistant._speak_standalone_message_async.assert_not_called()
    assert mock_assistant._last_heartbeat_speak_time > 0


@pytest.mark.asyncio
async def test_heartbeat_speak_in_text_mode_is_ui_only(mock_assistant):
    mock_assistant.output_muted = True  # Output is now independent of the mic gate.
    async def gen():
        yield "晚點記得看看行事曆。"

    mock_assistant.running = True
    mock_assistant.voice_paused = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant.presence_tracker.is_present = MagicMock(return_value=True)
    mock_assistant._speak_standalone_message_async = AsyncMock()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "晚點記得看看行事曆。",
        update_existing=False,
    )
    mock_assistant._speak_standalone_message_async.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_speak_uses_tts_and_enters_hot_listen(mock_assistant):
    async def gen():
        yield "五分鐘後要出門囉。"

    async def fake_speak(text, target_state=State.IDLE_LISTEN):
        mock_assistant.sm.transition(target_state)

    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant.presence_tracker.is_present = MagicMock(return_value=True)
    mock_assistant._speak_standalone_message_async = AsyncMock(side_effect=fake_speak)

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "五分鐘後要出門囉。",
        update_existing=False,
    )
    mock_assistant._speak_standalone_message_async.assert_awaited_once_with(
        "五分鐘後要出門囉。",
        target_state=State.HOT_LISTEN,
    )
    assert mock_assistant.sm.current_state == State.HOT_LISTEN


@pytest.mark.asyncio
async def test_heartbeat_speak_is_throttled(mock_assistant):
    async def gen():
        yield "該起來活動一下了。"

    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant.presence_tracker.is_present = MagicMock(return_value=True)
    mock_assistant._speak_standalone_message_async = AsyncMock()
    mock_assistant._last_heartbeat_speak_time = time.time()

    await mock_assistant._on_heartbeat_fire()

    mock_assistant.on_message.assert_not_called()
    mock_assistant._speak_standalone_message_async.assert_not_called()


@pytest.mark.asyncio
async def test_heartbeat_backend_error_output_records_failure_without_speaking(mock_assistant, mocker):
    async def gen():
        yield "Error: failed to send message: trajectory not found: stale-session"

    mock_assistant.running = True
    mock_assistant.on_message = MagicMock()
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen())
    mock_assistant._speak_standalone_message_async = AsyncMock()
    spy_record_failure = mocker.spy(mock_assistant, "_record_llm_failure")

    await mock_assistant._on_heartbeat_fire()

    spy_record_failure.assert_called_once_with(
        mode="heartbeat",
        reason="backend_error_output:client_error_text",
        request_id=ANY,
    )
    mock_assistant.on_message.assert_not_called()
    mock_assistant._speak_standalone_message_async.assert_not_called()


@pytest.mark.asyncio
async def test_preempt_heartbeat_timeout_is_bounded_when_cancel_hangs(mock_assistant, mocker):
    cancel_cleaned = asyncio.Event()

    async def stuck_cancel():
        try:
            await asyncio.Future()
        finally:
            cancel_cleaned.set()

    mocker.patch("core.assistant._HEARTBEAT_PREEMPT_TIMEOUT", 0.05)
    mock_assistant._heartbeat_active = True
    mock_assistant._heartbeat_cancel_event = asyncio.Event()
    mock_assistant.llm_client.cancel = AsyncMock(side_effect=stuck_cancel)

    started_at = time.monotonic()
    await mock_assistant._preempt_heartbeat_if_needed()
    elapsed = time.monotonic() - started_at

    assert elapsed < 0.2
    assert mock_assistant._heartbeat_cancel_event.is_set() is True
    await asyncio.wait_for(cancel_cleaned.wait(), timeout=0.1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cancel_reason", "expected_status"),
    [(None, "cancelled"), ("preempted", "preempted")],
)
async def test_heartbeat_cancelled_cleans_up_generator(
    mock_assistant,
    mocker,
    cancel_reason,
    expected_status,
):
    class ControlledAsyncGen:
        def __init__(self):
            self.closed = False

        async def __anext__(self):
            await asyncio.sleep(0)
            raise StopAsyncIteration

        async def aclose(self):
            self.closed = True

    gen = ControlledAsyncGen()
    mock_assistant._heartbeat_cancel_event = asyncio.Event()
    mock_assistant._heartbeat_cancel_event.set()
    mock_assistant._heartbeat_cancel_reason = cancel_reason
    mock_assistant.llm_client.send_message = MagicMock(return_value=gen)
    log_llm_io = mocker.patch("core.assistant.log_llm_io")

    await mock_assistant._execute_heartbeat_request("hb-test")

    assert gen.closed is True
    mock_assistant.llm_client.cancel.assert_awaited()
    output_call = next(
        call
        for call in log_llm_io.call_args_list
        if call.args[0] == "llm_output"
    )
    assert output_call.kwargs["status"] == expected_status


@pytest.mark.asyncio
async def test_schedule_user_preemption_logs_preempted_status(mock_assistant, mocker):
    started = asyncio.Event()

    scheduled_claim = {
        "schedule_id": "sched-test",
        "claim_id": "claim-test",
        "schedule": {"title": "test", "task_prompt": "test"},
    }
    async def waiting_stream(_prompt):
        started.set()
        await asyncio.Event().wait()
        yield "unused"

    mock_assistant.running = True
    mock_assistant.schedule_manager.claim_due_job.return_value = scheduled_claim
    mock_assistant.llm_client.send_message = waiting_stream
    log_llm_io = mocker.patch("core.assistant.log_llm_io")
    log_event = mocker.patch("core.assistant.log_event")

    async with asyncio.timeout(2):
        poll = asyncio.create_task(mock_assistant._on_schedule_poll())
        await started.wait()
        mock_assistant._heartbeat_cancel_reason = "preempted"
        mock_assistant._heartbeat_cancel_event.set()
        await poll

    output_call = next(
        call
        for call in log_llm_io.call_args_list
        if call.args[0] == "llm_output"
    )
    assert output_call.kwargs["status"] == "preempted"
    metrics = next(call for call in log_event.call_args_list if call.args[2] == "pipeline.turn_metrics")
    assert metrics.kwargs["outcome"] == "preempted"
    assert metrics.kwargs["completed"] is False


@pytest.mark.asyncio
async def test_build_heartbeat_prompt_uses_configured_interval(mock_assistant, mocker):
    mocker.patch.object(mock_assistant, "_resolve_heartbeat_interval_seconds", return_value=180.0)

    prompt = mock_assistant._build_heartbeat_prompt()

    assert "每3分鐘" in prompt
    assert "若附近可能無人" in prompt
    assert "[HEARTBEAT_NOP]" in prompt
    assert "[HEARTBEAT_SILENT]" in prompt
    assert "Heartbeat checks must be read-only" in prompt
    assert "Do not run shell commands, tests" in prompt
    assert "執行完工具" not in prompt
    assert "不要因無人而將應顯示的提醒改成 NOP 或 SILENT" in prompt
    assert "Due schedules are dispatched separately" in prompt


def test_build_llm_prompt_includes_active_whiteboard_hint(mock_assistant):
    mock_assistant.whiteboard_manager = MagicMock()
    mock_assistant.whiteboard_manager.get_active.return_value = {
        "content_id": "wb_1",
        "content_type": "markdown",
        "title": "今日白板",
    }

    prompt = mock_assistant._build_llm_prompt("你好", current_time="2026年6月28日 12:00（Sunday）")

    assert "UI 白板目前保留一份 active content" in prompt
    assert "markdown「今日白板」" in prompt
    assert "content_id=wb_1" in prompt
    assert prompt.endswith("你好")


def test_build_llm_prompt_tells_agent_to_reload_active_html(mock_assistant):
    mock_assistant.whiteboard_manager = MagicMock()
    mock_assistant.whiteboard_manager.get_active.return_value = {
        "content_id": "wb_html",
        "content_type": "html",
        "title": "滾球遊戲",
    }

    prompt = mock_assistant._build_llm_prompt("把球改大一點", current_time="2026年9月13日 12:00（Sunday）")

    assert "可直接操作的互動式 HTML" in prompt
    assert "whiteboard tool 的 reload" in prompt
    assert "content_id=wb_html" in prompt


def test_build_llm_prompt_omits_whiteboard_hint_when_inactive(mock_assistant):
    mock_assistant.whiteboard_manager = MagicMock()
    mock_assistant.whiteboard_manager.get_active.return_value = None

    prompt = mock_assistant._build_llm_prompt("你好", current_time="2026年6月28日 12:00（Sunday）")

    assert "UI 白板目前保留一份 active content" not in prompt
    assert "你好" in prompt


def test_heartbeat_and_scheduled_prompts_do_not_include_whiteboard_hint_by_default(mock_assistant):
    mock_assistant.whiteboard_manager = MagicMock()
    mock_assistant.whiteboard_manager.get_active.return_value = {
        "content_id": "wb_1",
        "content_type": "markdown",
        "title": "今日白板",
    }
    scheduled_claim = {
        "schedule_id": "sched_1",
        "claim_id": "claim_1",
        "schedule": {
            "title": "提醒",
            "task_prompt": "提醒喝水。",
            "report": {"required": False},
        },
    }

    heartbeat_prompt = mock_assistant._build_heartbeat_prompt()
    scheduled_prompt = mock_assistant._build_scheduled_task_prompt(scheduled_claim)

    assert "UI 白板目前保留一份 active content" not in heartbeat_prompt
    assert "UI 白板目前保留一份 active content" not in scheduled_prompt


def test_hidden_whiteboard_hint_does_not_claim_character_is_covered(mock_assistant):
    mock_assistant.whiteboard_manager = MagicMock()
    mock_assistant.whiteboard_manager.get_active.return_value = {
        "content_id": "hidden_board", "content_type": "html", "hidden": True,
    }
    hint = mock_assistant._active_whiteboard_context_hint()
    assert "設定為隱藏" in hint
    assert "restore" in hint
    assert "reload 保留隱藏狀態" in hint
    assert "人物畫面正被白板覆蓋" not in hint


@pytest.mark.parametrize("voice_output,muted,expected", [
    (True, False, "打字的回覆也可能朗讀"),
    (True, True, "目前只顯示文字，不朗讀"),
    (False, True, "目前只顯示文字，不朗讀"),
])
def test_ui_prompt_separates_text_input_from_voice_output(mock_assistant, voice_output, muted, expected):
    mock_assistant.voice_input_enabled = False
    mock_assistant.voice_output_enabled = voice_output
    mock_assistant.output_muted = muted
    prompt = mock_assistant._build_llm_prompt("Hello", current_time="now")
    assert "固定文字" in prompt and expected in prompt
    assert "對話氣泡不渲染 Markdown" in prompt
    assert "操作工具前讀 TOOLS.md" in prompt


@pytest.mark.asyncio
async def test_heartbeat_failure_recorded_once(mock_assistant, mocker):
    class FailingAsyncGen:
        async def __anext__(self):
            raise RuntimeError("boom")

        async def aclose(self):
            return None

    mock_assistant.llm_client.send_message = MagicMock(return_value=FailingAsyncGen())
    spy_record_failure = mocker.spy(mock_assistant, "_record_llm_failure")

    await mock_assistant._execute_heartbeat_request("hb-fail")

    spy_record_failure.assert_called_once_with(
        mode="heartbeat",
        reason="exception:RuntimeError",
        request_id="hb-fail",
    )

@pytest.mark.asyncio
async def test_speak_prompt_and_enter_hot_listen_success(mock_assistant, mocker):
    mock_assistant.audio_player.is_playing = False
    mock_assistant.user_activity_prompt_active = True
    mock_assistant.user_activity_interrupt_signal.is_set.return_value = False
    mock_assistant.tts_engine.speak_stream = AsyncMock()
    mock_assistant.on_message = MagicMock()

    await mock_assistant._speak_prompt_and_enter_hot_listen("請問有甚麼事嗎？")

    mock_assistant.on_message.assert_called_once_with(
        "assistant",
        "請問有甚麼事嗎？",
        update_existing=False,
    )
    mock_assistant.audio_player.reset_interrupt.assert_called_once()
    mock_assistant.tts_engine.speak_stream.assert_awaited_once()
    assert mock_assistant.sm.current_state == State.HOT_LISTEN
    assert mock_assistant.user_activity_prompt_active is False

@pytest.mark.asyncio
async def test_speak_prompt_and_enter_hot_listen_respects_hot_listen_toggle(mock_assistant, mocker):
    mock_assistant.audio_player.is_playing = False
    mock_assistant.user_activity_prompt_active = True
    mock_assistant.user_activity_interrupt_signal.is_set.return_value = False
    mock_assistant.tts_engine.speak_stream = AsyncMock()

    def config_get(section, key, default=None):
        if (section, key) == ("hot_listen", "enabled"):
            return False
        return default

    mocker.patch("core.assistant.config.get", side_effect=config_get)

    await mock_assistant._speak_prompt_and_enter_hot_listen("請問有甚麼事嗎？")

    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    assert mock_assistant.user_activity_prompt_active is False

@pytest.mark.asyncio
async def test_speak_prompt_and_enter_hot_listen_skips_transition_when_state_changes(mock_assistant):
    mock_assistant.audio_player.is_playing = False
    mock_assistant.user_activity_prompt_active = True

    async def fake_speak(*args, **kwargs):
        mock_assistant.sm.transition(State.COLLECTING)

    mock_assistant.tts_engine.speak_stream = AsyncMock(side_effect=fake_speak)

    await mock_assistant._speak_prompt_and_enter_hot_listen("請問有甚麼事嗎？")

    assert mock_assistant.sm.current_state == State.COLLECTING
    assert mock_assistant.user_activity_prompt_active is False

@pytest.mark.asyncio
@pytest.mark.parametrize("voice_output_enabled", [False, True])
async def test_text_request_logs_input_mode_once_with_or_without_speech(
    mock_assistant, mocker, voice_output_enabled
):
    mock_assistant.voice_output_enabled = voice_output_enabled
    mock_assistant.audio_player.is_playing = False
    mock_assistant.chunker.add_token.return_value = ["hello"]
    mock_assistant.chunker.flush.return_value = []
    mocker.patch.object(mock_assistant, "_hot_listen_enabled", return_value=False)
    mocker.patch.object(mock_assistant, "_should_skip_llm_request", return_value=False)
    mocker.patch.object(mock_assistant, "can_accept_text_message", return_value=True)
    log_event = mocker.patch("core.assistant.log_event")
    log_llm_io = mocker.patch("core.assistant.log_llm_io")
    submitted = []
    mocker.patch.object(mock_assistant, "_submit_request", side_effect=
                        lambda coro, *_args, **_kwargs: submitted.append(coro))
    spoken = []

    async def stream(_prompt):
        yield "hello"

    async def tts_worker(queue):
        while (sentence := await queue.get()) is not None:
            spoken.append(sentence)

    mock_assistant.llm_client.send_message = stream
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=tts_worker)

    assert mock_assistant.send_text_message("hello") == (True, None)
    await submitted.pop()

    started = [c for c in log_event.call_args_list if c.args[2] == "llm.request_started"]
    assert len(started) == 1
    request_id = started[0].kwargs["request_id"]
    request_events = [c for c in log_event.call_args_list
                      if c.kwargs.get("request_id") == request_id and "mode" in c.kwargs]
    assert all(c.kwargs["mode"] == "text" for c in request_events)
    assert [c.args[0] for c in log_llm_io.call_args_list] == ["llm_input", "llm_output"]
    assert all(c.kwargs["mode"] == "text" for c in log_llm_io.call_args_list)
    assert log_llm_io.call_args_list[-1].kwargs["status"] == "completed"
    assert spoken == (["hello"] if voice_output_enabled else [])


@pytest.mark.asyncio
async def test_spoken_text_request_failure_preserves_text_mode(mock_assistant, mocker):
    mock_assistant.voice_output_enabled = True
    mock_assistant.audio_player.is_playing = False
    log_llm_io = mocker.patch("core.assistant.log_llm_io")
    record_failure = mocker.patch.object(mock_assistant, "_record_llm_failure")
    mocker.patch.object(mock_assistant, "_refresh_session_async", new=AsyncMock())

    async def broken_stream(_prompt):
        raise RuntimeError("backend failed")
        yield "unreachable"

    async def tts_worker(queue):
        while await queue.get() is not None:
            pass

    mock_assistant.llm_client.send_message = broken_stream
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=tts_worker)

    await mock_assistant._execute_text_llm_request("hello", request_id="spoken-text-error")

    record_failure.assert_called_once_with(
        mode="text", reason="exception:RuntimeError", request_id="spoken-text-error"
    )
    assert log_llm_io.call_args.kwargs["mode"] == "text"
    assert log_llm_io.call_args.kwargs["status"] == "exception:RuntimeError"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_llm_timeout_normalization_rejects_nonfinite_values(value):
    assert VoiceAssistant._normalize_timeout_seconds(value, 90.0) == 90.0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_llm_failure_threshold_normalization_rejects_nonfinite_values(value):
    assert VoiceAssistant._normalize_positive_int(value, 3) == 3


@pytest.mark.asyncio
async def test_execute_text_llm_request_success(mock_assistant):
    mock_assistant.voice_output_enabled = False  # Fixed text output selected at startup.
    async def stream(_prompt):
        yield "hello"
        yield " world"

    messages = []
    mock_assistant.llm_client.send_message = stream
    mock_assistant.on_message = MagicMock(side_effect=lambda role, text: messages.append((role, text)))

    await mock_assistant._execute_text_llm_request("hello")

    assert messages[-1] == ("assistant", "hello world")
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN


@pytest.mark.asyncio
async def test_empty_text_response_records_failure_and_refreshes(mock_assistant, mocker):
    mock_assistant.voice_output_enabled = False
    async def empty_stream(_prompt):
        if False:
            yield ""
    mock_assistant.llm_client.send_message = empty_stream
    failure = mocker.patch.object(mock_assistant, "_record_llm_failure")
    refresh = mocker.patch.object(mock_assistant, "_refresh_session_async", new_callable=AsyncMock)
    log_io = mocker.patch("core.assistant.log_llm_io")
    await mock_assistant._execute_text_llm_request("hello", request_id="empty-text")
    failure.assert_called_once_with(mode="text", reason="empty_response", request_id="empty-text")
    refresh.assert_awaited_once()
    output = next(call for call in log_io.call_args_list if call.args[0] == "llm_output")
    assert output.kwargs["status"] == "empty_response"

@pytest.mark.asyncio
async def test_execute_text_llm_request_includes_interrupt_notice(mock_assistant, mocker):
    mock_assistant.voice_output_enabled = False
    prompts = []

    async def stream(prompt):
        prompts.append(prompt)
        if False:
            yield ""

    mock_assistant.llm_client.send_message = stream
    mock_assistant.on_message = MagicMock()
    mocker.patch.object(
        mock_assistant,
        "_consume_pending_interrupt_notice",
        return_value="上一輪語音回覆在播放途中被打斷。",
    )

    await mock_assistant._execute_text_llm_request("hello")

    assert "上一輪語音回覆在播放途中被打斷。" in prompts[0]
    assert "hello" in prompts[0]

@pytest.mark.asyncio
async def test_execute_text_llm_request_failure_reports_error(mock_assistant):
    mock_assistant.voice_output_enabled = False
    mock_assistant.llm_client.send_message = MagicMock(side_effect=Exception("boom"))
    mock_assistant.on_message = MagicMock()

    await mock_assistant._execute_text_llm_request("hello")

    mock_assistant.on_message.assert_called()
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN


@pytest.mark.asyncio
async def test_typed_backend_unavailable_never_records_success_or_delivers_report(
    mock_assistant,
    mocker,
):
    mock_assistant.voice_output_enabled = False
    async def unavailable(_prompt):
        raise LLMBackendUnavailableError("backend unavailable")
        yield ""

    mock_assistant.llm_client.send_message = unavailable
    mock_assistant.on_message = MagicMock()
    record_success = mocker.patch.object(mock_assistant, "_record_llm_success")
    mark_delivered = mocker.patch.object(
        mock_assistant,
        "_mark_delivered_reports_for_request",
    )
    record_failure = mocker.patch.object(mock_assistant, "_record_llm_failure")

    await mock_assistant._execute_text_llm_request("hello", request_id="req-unavailable")

    record_success.assert_not_called()
    mark_delivered.assert_not_called()
    record_failure.assert_called_once_with(
        mode="text",
        reason="exception:LLMBackendUnavailableError",
        request_id="req-unavailable",
    )
    mock_assistant.on_message.assert_any_call(
        "assistant",
        "抱歉，AI 後端目前連線不穩，請稍後再試一次。",
    )

@pytest.mark.asyncio
async def test_execute_text_llm_request_timeout_cancels_client(mock_assistant, mocker):
    mock_assistant.voice_output_enabled = False
    mock_assistant.llm_client.cancel = AsyncMock()
    log_event = mocker.patch("core.assistant.log_event")

    async def slow_stream(_prompt):
        yield "partial"
        await asyncio.sleep(0.05)
        yield "late"

    mock_assistant.llm_client.send_message = slow_stream
    mock_assistant.on_message = MagicMock()

    def config_get(section, key, default=None):
        values = {
            ("llm", "response_timeout_seconds"): 90.0,
            ("llm", "first_token_timeout_seconds"): 90.0,
            ("llm", "stream_idle_timeout_seconds"): 0.001,
        }
        return values.get((section, key), default if default is not None else MagicMock())

    with patch("core.assistant.config.get", side_effect=config_get):
        await mock_assistant._execute_text_llm_request("hello")

    mock_assistant.llm_client.cancel.assert_called_once()
    assert mock_assistant.sm.current_state == State.IDLE_LISTEN
    timeout_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.timeout"]
    completed_calls = [call for call in log_event.call_args_list if call.args[2] == "llm.completed"]
    assert timeout_calls[0].kwargs["stage"] == "stream_idle"
    assert completed_calls == []


@pytest.mark.asyncio
async def test_interrupt_send_does_not_cancel_replacement_turn_or_reorder_llm_io(
    mock_assistant,
    mocker,
):
    """Regression for 2026-11-18 20:37:16: cancelling a speaking text turn must not cancel turn 2."""
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    mock_assistant.voice_output_enabled = True
    mock_assistant.voice_input_enabled = False
    mock_assistant.interrupt_signal = asyncio.Event()
    mock_assistant.async_loop = asyncio.get_running_loop()
    mock_assistant.audio_player.software_silent_at = None
    mock_assistant.audio_player.is_playing = True
    mock_assistant.chunker.add_token.side_effect = lambda token: [token]
    mock_assistant.chunker.flush.return_value = []
    mocker.patch.object(mock_assistant, "_hot_listen_enabled", return_value=False)
    mocker.patch.object(mock_assistant, "_should_skip_llm_request", return_value=False)
    mocker.patch.object(mock_assistant, "_refresh_session_async", new=AsyncMock())

    submitted_tasks = []

    def submit_task(coro):
        task = asyncio.create_task(coro)
        submitted_tasks.append(task)
        return task

    mock_assistant._submit_coroutine = submit_task

    turn1_speaking = asyncio.Event()

    class FakeACPClient:
        def __init__(self):
            self.cancel_calls = 0
            self.active_turn = None
            self.cancelled_active_turns = []

        def request_cancel(self):
            pass

        async def cancel(self):
            self.cancel_calls += 1
            if self.active_turn is not None:
                self.cancelled_active_turns.append(self.active_turn)

        async def send_message(self, prompt):
            if "turn-1-prompt" in prompt:
                self.active_turn = 1
                try:
                    yield "first reply。"
                finally:
                    self.active_turn = None
                return
            self.active_turn = 2
            try:
                await asyncio.sleep(0)
                if 2 in self.cancelled_active_turns:
                    return
                yield "second reply。"
            finally:
                self.active_turn = None

    fake_client = FakeACPClient()
    mock_assistant.llm_client = fake_client

    async def tts_worker(q):
        while (sentence := await q.get()) is not None:
            if sentence == "first reply。":
                turn1_speaking.set()
            else:
                mock_assistant.audio_player.is_playing = False

    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=tts_worker)
    log_event_mock = mocker.patch("core.assistant.log_event")
    log_llm_io_mock = mocker.patch("core.assistant.log_llm_io")

    assert mock_assistant.send_text_message("turn-1-prompt") == (True, None)
    await asyncio.wait_for(turn1_speaking.wait(), timeout=1.0)
    await asyncio.sleep(0)

    # Simulate UI "interrupt and send" immediately back-to-back.
    assert mock_assistant.interrupt(source="ui") is True
    assert mock_assistant.send_text_message("turn-2-prompt") == (True, None)

    await asyncio.gather(*submitted_tasks, return_exceptions=True)

    assert fake_client.cancel_calls == 0
    assert fake_client.cancelled_active_turns == []
    assert [c.args[0] for c in log_llm_io_mock.call_args_list] == [
        "llm_input",
        "llm_output",
        "llm_input",
        "llm_output",
    ]
    assert log_llm_io_mock.call_args_list[1].kwargs["status"] == "interrupted"
    assert log_llm_io_mock.call_args_list[3].kwargs["status"] == "completed"
    assert log_llm_io_mock.call_args_list[3].args[1] == "second reply。"

    metric_calls = [
        item
        for item in log_event_mock.call_args_list
        if len(item.args) >= 3 and item.args[2] == "pipeline.turn_metrics"
    ]
    assert [(m.kwargs["outcome"], m.kwargs["completed"]) for m in metric_calls] == [
        ("cancelled", False),
        ("completed", True),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("voice_output_enabled", [False, True])
async def test_failed_llm_turn_records_failure_outcome_in_pipeline_metrics(
    mock_assistant,
    mocker,
    voice_output_enabled,
):
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    mock_assistant.voice_output_enabled = voice_output_enabled
    mock_assistant.audio_player.is_playing = False
    mock_assistant.interrupt_signal = asyncio.Event()
    mock_assistant.chunker.flush.return_value = []
    mocker.patch.object(mock_assistant, "_hot_listen_enabled", return_value=False)
    mocker.patch.object(mock_assistant, "_should_skip_llm_request", return_value=False)
    mocker.patch.object(mock_assistant, "_refresh_session_async", new=AsyncMock())

    async def empty_stream(_prompt):
        if False:
            yield ""

    async def tts_worker(q):
        while await q.get() is not None:
            pass

    mock_assistant.llm_client.send_message = empty_stream
    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=tts_worker)
    log_event_mock = mocker.patch("core.assistant.log_event")
    mock_assistant._submit_coroutine = lambda coro: asyncio.create_task(coro)

    task = mock_assistant._submit_request(
        mock_assistant._execute_text_llm_request("hello", request_id="empty-metrics"),
        mock_assistant.llm_client,
        source=TurnSource.TEXT,
        request_id="empty-metrics",
    )
    await task

    metric_calls = [
        item
        for item in log_event_mock.call_args_list
        if len(item.args) >= 3 and item.args[2] == "pipeline.turn_metrics"
    ]
    assert len(metric_calls) == 1
    assert metric_calls[0].kwargs["outcome"] == "empty_response"
    assert metric_calls[0].kwargs["completed"] is False


@pytest.mark.asyncio
async def test_cancelled_turn_in_text_only_mode_emits_pipeline_metrics(
    mock_assistant,
    mocker,
):
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    mock_assistant.voice_input_enabled = False
    mock_assistant.voice_output_enabled = False
    mock_assistant.interrupt_signal = asyncio.Event()
    mock_assistant.async_loop = asyncio.get_running_loop()
    mock_assistant.audio_player.software_silent_at = None
    mock_assistant._submit_coroutine = lambda coro: asyncio.create_task(coro)
    started = asyncio.Event()

    async def blocking_stream(_prompt):
        started.set()
        await asyncio.Event().wait()
        yield "unreachable"

    mock_assistant.llm_client.send_message = blocking_stream
    log_event_mock = mocker.patch("core.assistant.log_event")

    task = mock_assistant._submit_request(
        mock_assistant._execute_text_llm_request("hello", request_id="cancel-text-only"),
        mock_assistant.llm_client,
        source=TurnSource.TEXT,
        request_id="cancel-text-only",
    )
    await asyncio.wait_for(started.wait(), timeout=1.0)
    assert mock_assistant.interrupt(source="ui") is True
    with pytest.raises(asyncio.CancelledError):
        await task

    metric_calls = [
        item
        for item in log_event_mock.call_args_list
        if len(item.args) >= 3 and item.args[2] == "pipeline.turn_metrics"
    ]
    assert len(metric_calls) == 1
    assert metric_calls[0].kwargs["outcome"] == "cancelled"
    assert metric_calls[0].kwargs["completed"] is False


def test_idle_listen_caps_sentence_builder_buffer(mock_assistant):
    from core.sentence_builder import SentenceBuilder

    builder = SentenceBuilder()
    mock_assistant.sentence_builder = builder
    generation = mock_assistant._audio_pipeline_generation

    mock_assistant._consume_sentence_chunk(
        np.ones(512, dtype=np.int16),
        {"start": 0.0},
        generation,
        max_buffer_samples=1536,
    )
    for _ in range(10):
        mock_assistant._consume_sentence_chunk(
            np.ones(512, dtype=np.int16),
            None,
            generation,
            max_buffer_samples=1536,
        )

    assert sum(len(c) for c in builder.speech_buffer) == 1536


def test_warm_up_llm_skips_when_acp_client_already_ready(mock_assistant):
    mock_assistant.llm_client._start_acp = AsyncMock()
    ready = asyncio.Event()
    ready.set()
    mock_assistant.llm_client._ready_event = ready
    mock_assistant.llm_client.process = MagicMock(returncode=None)
    mock_assistant.llm_client._receive_task = None
    mock_assistant.async_loop = MagicMock()

    mock_assistant._warm_up_llm()

    mock_assistant._submit_coroutine.assert_not_called()


@pytest.mark.asyncio
async def test_send_text_message_keeps_interrupt_signal_while_previous_task_drains(mock_assistant):
    from core.assistant import _OutputInterruptSignal

    signal = asyncio.Event()
    signal.set()
    mock_assistant.interrupt_signal = signal
    mock_assistant.async_loop = asyncio.get_running_loop()

    gate = asyncio.Event()
    previous_task = asyncio.create_task(gate.wait())
    mock_assistant._active_request_task = previous_task
    mock_assistant.state_context["current_request_generation"] = 1
    output_signal = _OutputInterruptSignal(mock_assistant, signal, request_generation=1)

    future = MagicMock()
    mock_assistant._submit_coroutine = _mock_submit_returning(future)
    try:
        accepted, reason = mock_assistant.send_text_message("next")
        assert accepted is True
        assert reason is None
        assert signal.is_set() is True

        # Even if the shared interrupt_signal is later cleared for a new turn,
        # the superseded turn's output gate stays permanently set.
        mock_assistant.state_context["current_request_generation"] = 2
        signal.clear()
        assert output_signal.is_set() is True
    finally:
        gate.set()
        await previous_task


@pytest.mark.asyncio
async def test_text_mode_with_voice_output_drains_audio_status_and_records_playback_metric(
    mock_assistant,
    mocker,
):
    runtime = PipelineRuntime(
        RuntimeSelection(RuntimeMode.V2_5, PipelineSettings())
    )
    mock_assistant.pipeline_runtime = runtime
    mock_assistant.voice_input_enabled = False
    mock_assistant.voice_output_enabled = True
    mock_assistant.output_muted = False
    mock_assistant.interrupt_signal = asyncio.Event()
    mock_assistant.async_loop = asyncio.get_running_loop()
    mock_assistant.chunker.add_token.side_effect = lambda token: [token]
    mock_assistant.chunker.flush.return_value = []
    mock_assistant.audio_player.is_playing = False
    pcm_ts = time.monotonic()
    mock_assistant.audio_player.first_nonzero_pcm_at = pcm_ts
    mock_assistant.audio_player.software_silent_at = None
    mock_assistant.audio_player.drain_status_events = MagicMock(
        side_effect=[["output underflow"], []]
    )
    mark_spy = mocker.spy(runtime, "mark")
    mocker.patch.object(mock_assistant, "_hot_listen_enabled", return_value=False)
    mocker.patch.object(mock_assistant, "_should_skip_llm_request", return_value=False)

    async def fake_send_message(_prompt):
        yield "測試回覆。"

    mock_assistant.llm_client.send_message = fake_send_message

    async def fake_tts_worker(q):
        while await q.get() is not None:
            mock_assistant.pipeline_runtime.mark("tts_started_at")
            mock_assistant.pipeline_runtime.mark("tts_first_chunk_at")

    mocker.patch.object(mock_assistant, "_tts_worker", side_effect=fake_tts_worker)

    submitted = []

    def submit_task(coro):
        task = asyncio.create_task(coro)
        submitted.append(task)
        return task

    mock_assistant._submit_coroutine = submit_task
    log_event_mock = mocker.patch("core.assistant.log_event")
    logger_warning = mocker.patch("core.assistant.logger.warning")

    assert mock_assistant.send_text_message("hello") == (True, None)
    await asyncio.gather(*submitted)

    assert mock_assistant.audio_player.drain_status_events.call_count >= 1
    logger_warning.assert_any_call("Audio output status: output underflow")
    mark_spy.assert_any_call("playback_started_at", timestamp=pcm_ts)
    metric_calls = [
        item
        for item in log_event_mock.call_args_list
        if len(item.args) >= 3 and item.args[2] == "pipeline.turn_metrics"
    ]
    assert len(metric_calls) == 1
    assert metric_calls[0].kwargs["completed"] is True
