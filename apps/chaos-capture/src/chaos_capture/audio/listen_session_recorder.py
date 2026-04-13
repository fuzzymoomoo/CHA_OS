from __future__ import annotations

import logging
import threading
from collections import deque
from queue import Queue

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)


class ListenSessionRecorder:
    def __init__(
        self,
        device_index: int | None = None,
        sample_rate: int = 16_000,
        channels: int = 1,
        *,
        speech_start_debounce_ms: int = 300,
        silence_close_window_ms: int = 900,
        discard_chunk_shorter_than_ms: int = 350,
        calibration_window_ms: int = 600,
        rms_threshold_multiplier: float = 2.6,
        min_open_threshold: float = 0.012,
    ) -> None:
        self.device_index = device_index
        self.sample_rate = sample_rate
        self.channels = channels
        self.speech_start_debounce_ms = speech_start_debounce_ms
        self.silence_close_window_ms = silence_close_window_ms
        self.discard_chunk_shorter_than_ms = discard_chunk_shorter_than_ms
        self.calibration_window_ms = calibration_window_ms
        self.rms_threshold_multiplier = rms_threshold_multiplier
        self.min_open_threshold = min_open_threshold

        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._recording = False
        self._all_frames: deque[np.ndarray] = deque()
        self._pre_roll: deque[np.ndarray] = deque(maxlen=8)
        self._calibration_rms: list[float] = []
        self._calibration_ms = 0.0
        self._open_threshold = self.min_open_threshold
        self._speech_candidate: list[np.ndarray] = []
        self._speech_candidate_ms = 0.0
        self._active_frames: list[np.ndarray] = []
        self._active_silence_ms = 0.0
        self._active_duration_ms = 0.0
        self._segment_queue: Queue[np.ndarray] = Queue()

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def segment_queue(self) -> Queue[np.ndarray]:
        return self._segment_queue

    def start(self) -> None:
        if self._recording:
            return
        with self._lock:
            self._all_frames.clear()
            self._pre_roll.clear()
            self._calibration_rms.clear()
            self._calibration_ms = 0.0
            self._open_threshold = self.min_open_threshold
            self._speech_candidate = []
            self._speech_candidate_ms = 0.0
            self._active_frames = []
            self._active_silence_ms = 0.0
            self._active_duration_ms = 0.0
        self._stream = sd.InputStream(
            device=self.device_index,
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            blocksize=1024,
            callback=self._callback,
        )
        self._stream.start()
        self._recording = True
        logger.info("Listen session started (device=%s, rate=%d)", self.device_index, self.sample_rate)

    def stop(self) -> np.ndarray:
        if not self._recording or self._stream is None:
            return np.array([], dtype="float32")
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self._recording = False

        with self._lock:
            self._finalize_active_segment_locked()
            if not self._all_frames:
                return np.array([], dtype="float32")
            audio = np.concatenate(list(self._all_frames), axis=0).flatten()
            self._all_frames.clear()
            self._pre_roll.clear()

        duration = len(audio) / self.sample_rate
        logger.info("Listen session stopped: %.1fs of audio captured", duration)
        return audio

    def _callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        if status:
            logger.warning("Audio callback status: %s", status)

        block = indata.copy()
        block_ms = (len(block) / self.sample_rate) * 1000.0
        rms = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0

        with self._lock:
            self._all_frames.append(block)
            self._pre_roll.append(block)
            self._update_calibration_locked(rms, block_ms)

            if rms >= self._open_threshold:
                if self._active_frames:
                    self._active_frames.append(block)
                    self._active_duration_ms += block_ms
                    self._active_silence_ms = 0.0
                else:
                    self._speech_candidate.append(block)
                    self._speech_candidate_ms += block_ms
                    if self._speech_candidate_ms >= self.speech_start_debounce_ms:
                        self._active_frames = list(self._speech_candidate)
                        self._active_duration_ms = (
                            len(self._active_frames) * block_ms
                            if block_ms > 0
                            else self._speech_candidate_ms
                        )
                        self._speech_candidate = []
                        self._speech_candidate_ms = 0.0
                        self._active_silence_ms = 0.0
            else:
                if self._active_frames:
                    self._active_frames.append(block)
                    self._active_duration_ms += block_ms
                    self._active_silence_ms += block_ms
                    if self._active_silence_ms >= self.silence_close_window_ms:
                        self._finalize_active_segment_locked()
                else:
                    self._speech_candidate = []
                    self._speech_candidate_ms = 0.0

    def _update_calibration_locked(self, rms: float, block_ms: float) -> None:
        if self._calibration_ms >= self.calibration_window_ms:
            return
        self._calibration_rms.append(rms)
        self._calibration_ms += block_ms
        if self._calibration_ms >= self.calibration_window_ms and self._calibration_rms:
            ambient = float(np.percentile(self._calibration_rms, 70))
            self._open_threshold = max(
                self.min_open_threshold,
                ambient * self.rms_threshold_multiplier,
            )
            logger.info("Listen session calibrated ambient RMS %.4f -> open threshold %.4f", ambient, self._open_threshold)

    def _finalize_active_segment_locked(self) -> None:
        if not self._active_frames:
            self._speech_candidate = []
            self._speech_candidate_ms = 0.0
            self._active_silence_ms = 0.0
            self._active_duration_ms = 0.0
            return

        segment = np.concatenate(self._active_frames, axis=0).flatten()
        duration_ms = (len(segment) / self.sample_rate) * 1000.0
        if duration_ms >= self.discard_chunk_shorter_than_ms:
            logger.info("Listen segment finalized: %.0fms", duration_ms)
            self._segment_queue.put(segment)
        else:
            logger.info("Discarded short listen segment: %.0fms", duration_ms)

        self._speech_candidate = []
        self._speech_candidate_ms = 0.0
        self._active_frames = []
        self._active_silence_ms = 0.0
        self._active_duration_ms = 0.0
