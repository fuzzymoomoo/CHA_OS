"""Dual-channel meeting recorder — mic input + system audio loopback (WASAPI)."""
from __future__ import annotations

import logging
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000


class MeetingRecorder:
    """Records microphone and system-speaker audio simultaneously."""

    def __init__(self, audio_dir: Path) -> None:
        self.audio_dir = audio_dir
        self._mic_frames: deque[np.ndarray] = deque()
        self._sys_frames: deque[np.ndarray] = deque()
        self._mic_stream: sd.InputStream | None = None
        self._sys_stream: sd.InputStream | None = None
        self.started_at: datetime | None = None

    @property
    def is_recording(self) -> bool:
        return self._mic_stream is not None

    @property
    def has_system_audio(self) -> bool:
        return self._sys_stream is not None

    def start(self) -> bool:
        """Start recording. Returns True if system audio loopback also started."""
        self._mic_frames.clear()
        self._sys_frames.clear()
        self.started_at = datetime.now(UTC)

        self._mic_stream = sd.InputStream(
            channels=1,
            samplerate=SAMPLE_RATE,
            dtype="float32",
            blocksize=1024,
            callback=self._mic_callback,
        )
        self._mic_stream.start()
        logger.info("Meeting mic recording started")

        loopback = _find_loopback_device()
        if loopback is not None:
            try:
                self._sys_stream = sd.InputStream(
                    device=loopback,
                    channels=1,
                    samplerate=SAMPLE_RATE,
                    dtype="float32",
                    blocksize=1024,
                    callback=self._sys_callback,
                    extra_settings=sd.WasapiSettings(loopback=True),
                )
                self._sys_stream.start()
                logger.info("Meeting system audio loopback started (device %d)", loopback)
            except Exception as exc:
                logger.warning("Loopback recording unavailable: %s", exc)
                self._sys_stream = None
        else:
            logger.warning("No WASAPI loopback device found — system audio not recorded")

        return self._sys_stream is not None

    def stop(self, title: str) -> tuple[Path | None, Path | None]:
        """Stop recording and save both wav files. Returns (mic_path, sys_path)."""
        if self._mic_stream:
            self._mic_stream.stop()
            self._mic_stream.close()
            self._mic_stream = None

        if self._sys_stream:
            self._sys_stream.stop()
            self._sys_stream.close()
            self._sys_stream = None

        self.audio_dir.mkdir(parents=True, exist_ok=True)
        ts = (self.started_at or datetime.now(UTC)).strftime("%Y%m%d_%H%M%S")
        safe = "".join(c for c in title if c.isalnum() or c in " -_")[:30].strip().replace(" ", "_")

        mic_path = self._save(self._mic_frames, f"meeting_{ts}_{safe}_mic.wav")
        sys_path = self._save(self._sys_frames, f"meeting_{ts}_{safe}_speaker.wav")

        self._mic_frames.clear()
        self._sys_frames.clear()
        return mic_path, sys_path

    def _save(self, frames: deque[np.ndarray], filename: str) -> Path | None:
        if not frames:
            return None
        audio = np.concatenate(list(frames), axis=0).flatten()
        path = self.audio_dir / filename
        sf.write(str(path), audio, SAMPLE_RATE)
        duration = len(audio) / SAMPLE_RATE
        logger.info("Saved %.1fs → %s", duration, path)
        return path

    def _mic_callback(self, indata: np.ndarray, frames: int, time_info: object, status: sd.CallbackFlags) -> None:
        if status:
            logger.debug("Mic status: %s", status)
        self._mic_frames.append(indata.copy())

    def _sys_callback(self, indata: np.ndarray, frames: int, time_info: object, status: sd.CallbackFlags) -> None:
        if status:
            logger.debug("Sys status: %s", status)
        self._sys_frames.append(indata.copy())


def _find_loopback_device() -> int | None:
    """Find the WASAPI loopback device index for the default speaker output."""
    try:
        hostapis = sd.query_hostapis()
        wasapi_idx = next(
            (i for i, h in enumerate(hostapis) if "WASAPI" in h["name"]),
            None,
        )
        if wasapi_idx is None:
            logger.debug("WASAPI host API not found")
            return None

        default_out_name = sd.query_devices(kind="output")["name"]
        devices = sd.query_devices()

        for i, d in enumerate(devices):
            if d["hostapi"] == wasapi_idx and d["name"] == default_out_name:
                logger.debug("Found loopback device: %d — %s", i, d["name"])
                return i

        logger.debug("No matching WASAPI output device found for loopback")
        return None
    except Exception as exc:
        logger.warning("Loopback device search failed: %s", exc)
        return None
