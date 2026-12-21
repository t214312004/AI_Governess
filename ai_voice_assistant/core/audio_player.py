from collections import deque
from dataclasses import dataclass, replace
import queue
import threading
import time
from typing import Protocol

import numpy as np
import sounddevice as sd

from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PlaybackBoundary:
    text: str
    start_sample: int
    end_sample: int


@dataclass(frozen=True, slots=True)
class PlaybackChunkMetadata:
    sentence_id: str
    sentence_text: str
    boundaries: tuple[PlaybackBoundary, ...] = ()
    start_sample: int = 0
    total_samples: int = 0


class PlaybackCancelSignal(Protocol):
    def is_set(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class PlaybackChunk:
    pcm_data: np.ndarray
    metadata: PlaybackChunkMetadata | None = None
    response_generation: int | None = None
    turn_id: str | None = None
    cancel_signal: PlaybackCancelSignal | None = None


@dataclass(frozen=True, slots=True)
class PlaybackProgressSnapshot:
    status: str
    sentence_text: str | None
    heard_text: str
    current_word: str | None
    remaining_text: str
    played_samples: int
    total_samples: int


class AudioPlayer:
    def __init__(
        self,
        sample_rate: int = 24000,
        channels: int = 1,
        blocksize: int = 1024,
        max_queue_chunks: int = 0,
        queue_put_timeout_seconds: float = 0.1,
        device=None,
    ):
        self.sample_rate = sample_rate
        self.device = device
        self.channels = channels
        self.blocksize = blocksize
        self.max_queue_chunks = max(0, int(max_queue_chunks))
        self.queue_put_timeout_seconds = max(0.0, float(queue_put_timeout_seconds))
        self.playback_queue = queue.Queue(maxsize=self.max_queue_chunks)
        self.interrupt_flag = False
        self.muted = False
        self._mute_epoch = 0
        self._mute_lock = threading.Lock()
        self.stream = None
        self._residual_data: np.ndarray | None = None
        self._residual_metadata: PlaybackChunkMetadata | None = None
        self._residual_generation: int | None = None
        self._residual_cancel_signal: PlaybackCancelSignal | None = None
        self._stream_lock = threading.Lock()
        self._finished_streams = []
        self._residual_lock = threading.Lock()
        self._tracking_lock = threading.Lock()
        self._generation_lock = threading.Lock()
        self._response_generation = 0
        self._first_nonzero_pcm_at: float | None = None
        self._software_silent_at: float | None = None
        self.queue_high_watermark = 0
        self.queue_overflow_count = 0
        self.stale_chunk_drop_count = 0
        self._active_metadata: PlaybackChunkMetadata | None = None
        self._active_played_samples = 0
        self._last_progress_snapshot: PlaybackProgressSnapshot | None = None
        self._playback_deadline = 0.0
        self._status_events = queue.SimpleQueue()
        self._output_levels = None
        self.prefer_low_latency = False

    def enable_output_levels(self, enabled: bool):
        """Opt in to a short history of scalar levels, never PCM or text."""
        self._output_levels = deque(maxlen=128) if enabled else None

    def output_level(self, *, display_latency: float = 0.0) -> tuple[float, str]:
        """Read the level due when a frame reaches the display.

        Only compensate time already buffered by the output device. For a
        missing DAC clock or a low-latency sink this falls back to current PCM.
        """
        generation, mute = self._response_generation, self._mute_epoch
        epoch = f"{generation}:{mute}"
        levels = self._output_levels
        if levels and not self.muted and not self.interrupt_flag:
            now = time.monotonic()
            for start, end, gen, version, rms, buffered in reversed(levels.copy()):
                when = now + min(display_latency, buffered)
                if gen == generation and version == mute and start <= when < end:
                    return rms, epoch
        return 0.0, epoch

    def _output_callback(self, outdata: np.ndarray, frames: int, time_info, status: sd.CallbackFlags):
        levels = self._output_levels
        # The UI leaves SPEAKING when is_playing becomes false. Keep that
        # deadline and the lips on the same clock, even with a deep device queue.
        dac_time = None
        if time_info is not None:
            delay = getattr(time_info, 'outputBufferDacTime', 0.0) - getattr(time_info, 'currentTime', 0.0)
            if 0 < delay < float('inf'):
                dac_time = time.monotonic() + delay
        mute_epoch = self._mute_epoch
        callback_generation = self.response_generation
        if status:
            self._status_events.put(str(status))

        if self.muted:
            outdata.fill(0)
            return
        if self.interrupt_flag:
            outdata.fill(0)
            with self._tracking_lock:
                if self._software_silent_at is None:
                    self._software_silent_at = time.monotonic()
            raise sd.CallbackStop()

        filled_frames = 0
        copied_audio_samples = 0
        cancellable_slices = []
        outdata.fill(0)

        while filled_frames < frames:
            copied_metadata = None
            copied_frames = 0
            with self._residual_lock:
                if self.response_generation != callback_generation:
                    break
                if (
                    self._residual_generation is not None
                    and self._residual_generation != callback_generation
                ) or (
                    self._residual_cancel_signal is not None
                    and self._residual_cancel_signal.is_set()
                ):
                    self._residual_data = None
                    self._residual_metadata = None
                    self._residual_generation = None
                    self._residual_cancel_signal = None
                    self.stale_chunk_drop_count += 1
                if self._residual_data is not None and len(self._residual_data) > 0:
                    copied_metadata = self._residual_metadata
                    needed = frames - filled_frames
                    copied_frames = min(len(self._residual_data), needed)
                    outdata[filled_frames:filled_frames + copied_frames, 0] = self._residual_data[:copied_frames]
                    if self._residual_cancel_signal is not None:
                        cancellable_slices.append((filled_frames, copied_frames, self._residual_cancel_signal))

                    if len(self._residual_data) > copied_frames:
                        self._residual_data = self._residual_data[copied_frames:]
                        if copied_metadata is not None:
                            self._residual_metadata = replace(
                                copied_metadata,
                                start_sample=copied_metadata.start_sample + copied_frames,
                            )
                    else:
                        self._residual_data = None
                        self._residual_metadata = None
                        self._residual_generation = None
                        self._residual_cancel_signal = None

            if copied_frames:
                self._advance_playback_progress(copied_metadata, copied_frames)
                copied_audio_samples += copied_frames
                filled_frames += copied_frames
                continue

            try:
                # An old callback must leave newly queued PCM for the next buffer.
                with self._generation_lock:
                    if self._response_generation != callback_generation:
                        break
                    payload = self.playback_queue.get_nowait()
            except queue.Empty:
                break

            if payload is None:
                break

            if self._payload_is_stale(payload):
                self.stale_chunk_drop_count += 1
                continue

            data, metadata = self._normalize_payload(payload)
            with self._residual_lock:
                if (
                    self.interrupt_flag
                    or self.muted
                    or self._mute_epoch != mute_epoch
                    or self.response_generation != callback_generation
                ):
                    break
                self._residual_data = data
                self._residual_metadata = metadata
                self._residual_generation = (
                    payload.response_generation if isinstance(payload, PlaybackChunk) else None
                )
                self._residual_cancel_signal = (
                    payload.cancel_signal if isinstance(payload, PlaybackChunk) else None
                )

        if self.muted or self._mute_epoch != mute_epoch:
            outdata.fill(0)
            return
        # Cancellation can arrive after PCM has already been copied to outdata.
        # Recheck before handing this callback's buffer back to PortAudio.
        if self.interrupt_flag:
            outdata.fill(0)
            with self._tracking_lock:
                if self._software_silent_at is None:
                    self._software_silent_at = time.monotonic()
            raise sd.CallbackStop()
        if self.response_generation != callback_generation:
            outdata.fill(0)
            return
        for start, count, signal in cancellable_slices:
            if signal.is_set():
                outdata[start:start + count].fill(0)
                copied_audio_samples -= count
        if copied_audio_samples > 0:
            with self._tracking_lock:
                callback_time = time.monotonic()
                if dac_time is None:
                    dac_time = callback_time
                if self._first_nonzero_pcm_at is None and np.any(outdata):
                    self._first_nonzero_pcm_at = callback_time
                self._playback_deadline = max(
                    self._playback_deadline,
                    dac_time + (copied_audio_samples / max(float(self.sample_rate), 1.0)),
                )
            if levels is not None:
                # Measure only the final int16 output, after all cancellation checks.
                # Cast before squaring. No UI, I/O or consumer lock in PortAudio.
                step = max(1, self.sample_rate // 50)
                buffered = max(0.0, dac_time - callback_time)
                samples = outdata[:, 0].astype(np.float32)
                for start in range(0, frames, step):
                    block = samples[start:start + step]
                    rms = (float(block @ block) / len(block)) ** .5 / 32768
                    levels.append((dac_time + start / self.sample_rate,
                                   dac_time + (start + len(block)) / self.sample_rate,
                                   callback_generation, mute_epoch, rms, buffered))

    @property
    def is_playing(self) -> bool:
        if self.muted:
            return False
        with self._residual_lock:
            has_residual = self._residual_data is not None
        with self._tracking_lock:
            has_buffered_output = time.monotonic() < self._playback_deadline
        return not self.playback_queue.empty() or has_residual or has_buffered_output

    def start(self):
        if self.muted:
            return
        self._close_finished_streams()
        new_stream = None
        with self._stream_lock:
            if self.stream is not None:
                logger.warning("Audio player is already running.")
                return
            stream_holder = {}

            def finished_callback():
                self._on_stream_finished(stream_holder.get("stream"))

            options = dict(samplerate=self.sample_rate, channels=self.channels, dtype="int16",
                           blocksize=self.blocksize, callback=self._output_callback,
                           finished_callback=finished_callback)
            if self.device is not None:
                options["device"] = self.device
            if self.prefer_low_latency:
                try:
                    new_stream = sd.OutputStream(**options, latency="low")
                except sd.PortAudioError:
                    logger.warning("Device refused low latency, retrying with its default buffer.")
            if new_stream is None:
                new_stream = sd.OutputStream(**options)
            stream_holder["stream"] = new_stream
            self.stream = new_stream

        try:
            self.interrupt_flag = False
            self._reset_progress_tracking()
            new_stream.start()
            logger.info(
                f"Started audio player (Sample rate: {self.sample_rate}, Block size: {self.blocksize})"
            )
        except Exception as e:
            with self._stream_lock:
                if self.stream is new_stream:
                    self.stream = None
            if new_stream is not None:
                try:
                    new_stream.close()
                except Exception:
                    pass
            logger.error(f"Failed to start audio player: {e}")
            raise

    def _on_stream_finished(self, finished_stream=None):
        logger.debug("Audio stream finished (stopped or interrupted).")
        with self._stream_lock:
            if finished_stream is None or self.stream is finished_stream:
                if self.stream is not None:
                    self._finished_streams.append(self.stream)
                self.stream = None

    def _close_finished_streams(self):
        # PortAudio operations must run outside its finished callback.
        with self._stream_lock:
            finished_streams = self._finished_streams
            self._finished_streams = []
        for stream in finished_streams:
            try:
                stream.close()
            except Exception:
                logger.warning("Failed to close finished audio output stream.", exc_info=True)

    def stop(self):
        with self._stream_lock:
            stream_to_stop = self.stream
            self.stream = None
        if stream_to_stop is not None:
            try:
                stream_to_stop.stop()
            except Exception:
                logger.warning("Failed to stop audio output stream.", exc_info=True)
            try:
                stream_to_stop.close()
            except Exception:
                logger.warning("Failed to close audio output stream.", exc_info=True)
            logger.info("Stopped audio player.")
        self._close_finished_streams()
        self._reset_progress_tracking()
        if self._output_levels is not None:
            self._output_levels.clear()

    @property
    def response_generation(self) -> int:
        with self._generation_lock:
            return self._response_generation

    @property
    def first_nonzero_pcm_at(self) -> float | None:
        with self._tracking_lock:
            return self._first_nonzero_pcm_at

    @property
    def software_silent_at(self) -> float | None:
        with self._tracking_lock:
            return self._software_silent_at

    def set_response_generation(self, generation: int) -> int:
        generation = int(generation)
        with self._generation_lock:
            if generation < self._response_generation:
                return self._response_generation
            if generation != self._response_generation:
                self._response_generation = generation
                with self._tracking_lock:
                    self._first_nonzero_pcm_at = None
                    self._software_silent_at = None
            return self._response_generation

    def invalidate_generation(self) -> int:
        with self._generation_lock:
            self._response_generation += 1
            generation = self._response_generation
        with self._tracking_lock:
            self._first_nonzero_pcm_at = None
            self._software_silent_at = None
        return generation

    def play(
        self,
        pcm_data: np.ndarray | PlaybackChunk,
        *,
        response_generation: int | None = None,
    ) -> bool:
        if self.interrupt_flag or self.muted:
            logger.warning("Interrupt flag is set, ignoring play request.")
            return False

        payload = pcm_data
        if isinstance(payload, PlaybackChunk):
            generation = (
                payload.response_generation
                if response_generation is None
                else int(response_generation)
            )
            if payload.cancel_signal is not None and payload.cancel_signal.is_set():
                return False
            if generation is not None and generation != self.response_generation:
                self.stale_chunk_drop_count += 1
                logger.debug(
                    "Dropping stale playback chunk: chunk_generation=%s current_generation=%s",
                    generation,
                    self.response_generation,
                )
                return False
            if payload.response_generation != generation:
                payload = replace(payload, response_generation=generation)
        elif response_generation is not None:
            if int(response_generation) != self.response_generation:
                self.stale_chunk_drop_count += 1
                return False
            payload = PlaybackChunk(pcm_data=payload, response_generation=int(response_generation))

        try:
            with self._mute_lock:
                if self.muted or self.interrupt_flag:
                    return False
                if self.max_queue_chunks:
                    self.playback_queue.put(payload, timeout=self.queue_put_timeout_seconds)
                else:
                    self.playback_queue.put(payload)
        except queue.Full:
            self.queue_overflow_count += 1
            logger.warning(
                "Playback queue is full; rejecting newest chunk (capacity=%s).",
                self.max_queue_chunks,
            )
            return False
        self.queue_high_watermark = max(
            self.queue_high_watermark,
            self.playback_queue.qsize(),
        )
        return True

    def interrupt(self) -> PlaybackProgressSnapshot | None:
        logger.info("Interrupting audio playback...")
        snapshot = self._capture_progress_snapshot()
        with self._stream_lock:
            has_active_stream = self.stream is not None
        self.invalidate_generation()
        self.interrupt_flag = True
        with self._residual_lock:
            self._residual_data = None
            self._residual_metadata = None
            self._residual_generation = None
            self._residual_cancel_signal = None
        # Free capacity for a producer blocked in Queue.put before taking its lock.
        self._drain_playback_queue()
        with self._mute_lock:
            self._drain_playback_queue()
        with self._tracking_lock:
            self._active_metadata = None
            self._active_played_samples = 0
            self._playback_deadline = 0.0
            if snapshot is not None:
                self._last_progress_snapshot = snapshot
            if not has_active_stream and self._software_silent_at is None:
                self._software_silent_at = time.monotonic()
        return snapshot

    def reset_interrupt(self):
        self.interrupt_flag = False
        with self._stream_lock:
            stream_to_close = self.stream
            self.stream = None
        if stream_to_close is not None:
            try:
                stream_to_close.stop()
            except Exception:
                logger.warning("Failed to stop stale audio output stream.", exc_info=True)
            try:
                stream_to_close.close()
            except Exception:
                logger.warning("Failed to close stale audio output stream.", exc_info=True)
        self._reset_progress_tracking()
        self.start()

    def set_muted(self, muted: bool):
        """Silence output without invalidating the active LLM generation."""
        with self._mute_lock:
            previous = self.muted
            self.muted = bool(muted)
            if previous != self.muted:
                self._mute_epoch += 1
            if self.muted:
                self._drain_playback_queue()
                with self._residual_lock:
                    self._residual_data = None
                    self._residual_metadata = None
                    self._residual_generation = None
                    self._residual_cancel_signal = None
                self._reset_progress_tracking()
        if previous and not self.muted:
            with self._stream_lock:
                stream_running = self.stream is not None
            if not stream_running:
                self.start()

    def _drain_playback_queue(self) -> None:
        while True:
            try:
                self.playback_queue.get_nowait()
            except queue.Empty:
                return

    def drain_status_events(self) -> list[str]:
        events = []
        while True:
            try:
                events.append(self._status_events.get_nowait())
            except queue.Empty:
                return events

    def _normalize_payload(
        self,
        payload: np.ndarray | PlaybackChunk,
    ) -> tuple[np.ndarray, PlaybackChunkMetadata | None]:
        if isinstance(payload, PlaybackChunk):
            return payload.pcm_data, payload.metadata
        return payload, None

    def _payload_is_stale(self, payload: np.ndarray | PlaybackChunk) -> bool:
        return (
            isinstance(payload, PlaybackChunk)
            and (
                (payload.response_generation is not None and payload.response_generation != self.response_generation)
                or (payload.cancel_signal is not None and payload.cancel_signal.is_set())
            )
        )

    def _advance_playback_progress(
        self,
        metadata: PlaybackChunkMetadata | None,
        sample_count: int,
    ) -> None:
        if metadata is None or not metadata.sentence_id:
            return

        with self._tracking_lock:
            if (
                self._active_metadata is None
                or self._active_metadata.sentence_id != metadata.sentence_id
            ):
                self._active_metadata = metadata
                self._active_played_samples = metadata.start_sample
            else:
                if (
                    metadata.total_samples > self._active_metadata.total_samples
                    or len(metadata.boundaries) > len(self._active_metadata.boundaries)
                ):
                    self._active_metadata = metadata
                if metadata.start_sample > self._active_played_samples:
                    self._active_played_samples = metadata.start_sample

            total_samples = metadata.total_samples or (metadata.start_sample + sample_count)
            self._active_played_samples = min(
                total_samples,
                self._active_played_samples + sample_count,
            )
            self._last_progress_snapshot = self._build_progress_snapshot_locked()

    def _capture_progress_snapshot(self) -> PlaybackProgressSnapshot | None:
        with self._tracking_lock:
            if self._active_metadata is not None:
                return self._build_progress_snapshot_locked()
            return self._last_progress_snapshot

    def _build_progress_snapshot_locked(self) -> PlaybackProgressSnapshot | None:
        if self._active_metadata is None:
            return self._last_progress_snapshot

        total_samples = self._active_metadata.total_samples
        played_samples = min(
            self._active_played_samples,
            total_samples or self._active_played_samples,
        )
        heard_text, current_word, remaining_text = self._estimate_sentence_progress(
            self._active_metadata.sentence_text,
            self._active_metadata.boundaries,
            played_samples,
            total_samples,
        )
        return PlaybackProgressSnapshot(
            status="playing" if played_samples > 0 else "queued",
            sentence_text=self._active_metadata.sentence_text,
            heard_text=heard_text,
            current_word=current_word,
            remaining_text=remaining_text,
            played_samples=played_samples,
            total_samples=total_samples,
        )

    def _reset_progress_tracking(self) -> None:
        with self._residual_lock:
            self._residual_data = None
            self._residual_metadata = None
            self._residual_generation = None
            self._residual_cancel_signal = None
        with self._tracking_lock:
            self._active_metadata = None
            self._active_played_samples = 0
            self._last_progress_snapshot = None
            self._playback_deadline = 0.0
            self._first_nonzero_pcm_at = None
            self._software_silent_at = None

    @staticmethod
    def _estimate_sentence_progress(
        sentence_text: str | None,
        boundaries: tuple[PlaybackBoundary, ...],
        played_samples: int,
        total_samples: int,
    ) -> tuple[str, str | None, str]:
        sentence_text = sentence_text or ""
        if not sentence_text:
            return "", None, ""

        if not boundaries:
            return AudioPlayer._estimate_progress_by_ratio(
                sentence_text,
                played_samples,
                total_samples,
            )

        heard_parts: list[str] = []
        current_word = None
        for boundary in boundaries:
            text = boundary.text or ""
            if not text:
                continue
            if played_samples >= boundary.end_sample:
                heard_parts.append(text)
                current_word = text
                continue
            if played_samples <= boundary.start_sample:
                break

            current_word = text
            partial = AudioPlayer._take_partial_text(
                text,
                played_samples - boundary.start_sample,
                max(boundary.end_sample - boundary.start_sample, 1),
            )
            if partial:
                heard_parts.append(partial)
            break

        heard_text = "".join(heard_parts)
        if sentence_text.startswith(heard_text):
            remaining_text = sentence_text[len(heard_text):]
        else:
            joined_boundary_text = "".join(boundary.text for boundary in boundaries if boundary.text)
            if joined_boundary_text:
                ratio = min(1.0, len(heard_text) / len(joined_boundary_text))
                cutoff = min(len(sentence_text), int(round(len(sentence_text) * ratio)))
                remaining_text = sentence_text[cutoff:]
            else:
                remaining_text = sentence_text

        return heard_text, current_word, remaining_text

    @staticmethod
    def _estimate_progress_by_ratio(
        sentence_text: str,
        played_samples: int,
        total_samples: int,
    ) -> tuple[str, str | None, str]:
        if total_samples <= 0:
            return "", None, sentence_text
        ratio = min(max(played_samples / total_samples, 0.0), 1.0)
        cutoff = min(len(sentence_text), int(round(len(sentence_text) * ratio)))
        heard_text = sentence_text[:cutoff]
        remaining_text = sentence_text[cutoff:]
        current_word = heard_text[-1:] or None
        return heard_text, current_word, remaining_text

    @staticmethod
    def _take_partial_text(text: str, played_samples: int, word_samples: int) -> str:
        if played_samples <= 0 or not text:
            return ""
        ratio = min(max(played_samples / word_samples, 0.0), 1.0)
        cutoff = min(len(text), int(round(len(text) * ratio)))
        return text[:cutoff]
