from __future__ import annotations

import logging
import threading
from collections import deque

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)


class Recorder:
    def __init__(
        self,
        device_index: int | None = None,
        sample_rate: int = 16_000,
        channels: int = 1,
    ) -> None:
        self.device_index = device_index
        self.sample_rate = sample_rate
        self.channels = channels
        self._stream: sd.InputStream | None = None
        self._frames: deque[np.ndarray] = deque()
        self._lock = threading.Lock()
        self._recording = False

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> None:
        if self._recording:
            return
        self._frames.clear()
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
        logger.info("Recording started (device=%s, rate=%d)", self.device_index, self.sample_rate)

    def stop(self) -> np.ndarray:
        if not self._recording or self._stream is None:
            return np.array([], dtype="float32")
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self._recording = False
        with self._lock:
            if not self._frames:
                return np.array([], dtype="float32")
            audio = np.concatenate(list(self._frames), axis=0)
            self._frames.clear()
        duration = len(audio) / self.sample_rate
        logger.info("Recording stopped: %.1fs of audio captured", duration)
        return audio.flatten()

    def _callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info: object,
        status: sd.CallbackFlags,
    ) -> None:
        if status:
            logger.warning("Audio callback status: %s", status)
        with self._lock:
            self._frames.append(indata.copy())
