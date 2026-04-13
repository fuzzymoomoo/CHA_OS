"""CHA_OS Listen Mode service with tray controls and session-based transcription."""
from __future__ import annotations

import logging
import queue
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

import httpx
import keyboard
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw

from chaos_capture.audio.device_manager import DeviceManager
from chaos_capture.audio.listen_session_recorder import ListenSessionRecorder
from chaos_capture.listen_settings import ListenSettings
from chaos_capture.transcription.models import TranscriptionModelInfo
from chaos_capture.transcription.whisper_runner import WhisperRunner

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("chaos.listen")


def _make_icon_image(recording: bool = False) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = (220, 50, 50) if recording else (70, 130, 220)
    draw.rounded_rectangle([6, 6, size - 6, size - 6], radius=16, fill=color)
    cx, cy = size // 2, size // 2
    draw.arc([cx - 18, cy - 18, cx + 18, cy + 18], start=300, end=60, fill="white", width=4)
    draw.arc([cx - 12, cy - 12, cx + 12, cy + 12], start=300, end=60, fill="white", width=4)
    draw.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill="white")
    return img


class ListenService:
    def __init__(self, settings: ListenSettings | None = None) -> None:
        self.settings = settings or ListenSettings()
        self._device_mgr = DeviceManager()
        self._recorder = ListenSessionRecorder(
            sample_rate=self.settings.sample_rate,
            channels=1,
            speech_start_debounce_ms=self.settings.speech_start_debounce_ms,
            silence_close_window_ms=self.settings.silence_close_window_ms,
            discard_chunk_shorter_than_ms=self.settings.discard_chunk_shorter_than_ms,
            calibration_window_ms=self.settings.calibration_window_ms,
            rms_threshold_multiplier=self.settings.rms_threshold_multiplier,
            min_open_threshold=self.settings.min_open_threshold,
        )
        self._whisper = WhisperRunner(
            TranscriptionModelInfo(
                model_size=self.settings.model_size,
                compute_type=self.settings.compute_type,
                device=self.settings.device,
            )
        )
        self._running = False
        self._session_active = False
        self._icon = None
        self._transcript_lock = threading.Lock()
        self._session_transcript_parts: list[str] = []
        self._last_transcript: str = ""
        self._segment_worker: threading.Thread | None = None

    def run(self) -> None:
        logger.info("CHA_OS Listen Mode starting up...")

        if not self._device_mgr.validate_device():
            logger.error("No valid audio input device found. Check your microphone settings.")
            sys.exit(1)

        default_dev = self._device_mgr.get_default_input()
        info = self._device_mgr.get_device_info(default_dev)
        logger.info("Using audio device: %s", info["name"])

        logger.info("Loading Whisper model (this may take a moment on first run)...")
        self._whisper.load_model()
        logger.info("Ready! Toggle Listen Mode with %s.", self.settings.hotkey)

        self._running = True
        self._segment_worker = threading.Thread(target=self._transcription_worker, daemon=True)
        self._segment_worker.start()
        try:
            keyboard.add_hotkey(self.settings.hotkey, self._toggle_session, suppress=False)
        except Exception:
            logger.exception("Failed to register Listen Mode hotkey: %s", self.settings.hotkey)
            raise
        self._run_tray()

    def _run_tray(self) -> None:
        import pystray

        self._icon = pystray.Icon(
            name="chaos-listen",
            icon=_make_icon_image(recording=False),
            title="CHA_OS Listen Mode",
            menu=pystray.Menu(
                pystray.MenuItem("Start Session", self._start_session_menu, enabled=lambda item: not self._session_active),
                pystray.MenuItem("Stop Session", self._stop_session_menu, enabled=lambda item: self._session_active),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    lambda item: f"Toggle ({self.settings.hotkey})",
                    action=lambda: None,
                    enabled=False,
                ),
                pystray.MenuItem(
                    lambda item: (
                        f"Last: {self._last_transcript[:60]}..."
                        if self._last_transcript
                        else "No listen sessions yet"
                    ),
                    action=lambda: None,
                    enabled=False,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._quit),
            ),
        )
        self._icon.run()

    def _toggle_session(self) -> None:
        if self._session_active:
            self._stop_session()
        else:
            self._start_session()

    def _start_session_menu(self, icon: object = None, item: object = None) -> None:
        self._start_session()

    def _stop_session_menu(self, icon: object = None, item: object = None) -> None:
        self._stop_session()

    def _start_session(self) -> None:
        if self._session_active:
            return
        self._session_active = True
        with self._transcript_lock:
            self._session_transcript_parts = []
        self._recorder.start()
        self._update_tray_icon(True)
        self._notify("CHA_OS Listen Mode", "Session started.")
        logger.info("Listen session is live.")

    def _stop_session(self) -> None:
        if not self._session_active:
            return
        self._session_active = False
        audio = self._recorder.stop()
        self._update_tray_icon(False)
        self._recorder.segment_queue.join()

        transcript = self._build_session_transcript()
        if not transcript.strip():
            self._notify("CHA_OS Listen Mode", "No speech captured.")
            logger.info("Listen session ended with no usable speech.")
            return

        audio_path = self._save_session_audio(audio) if self.settings.save_audio and len(audio) else None
        try:
            capture_id = self._submit_capture(transcript)
        except Exception as exc:
            recovery_path = self._write_recovery_file(transcript)
            logger.exception("Failed to submit listen capture")
            detail = f"Saved recovery transcript to {recovery_path.name}"
            if audio_path:
                detail = f"{detail}; audio kept at {audio_path.name}"
            self._notify("CHA_OS Listen Mode", detail)
            logger.error("Listen capture submission failed: %s", exc)
            return

        self._last_transcript = transcript
        self._notify("CHA_OS Listen Mode", f"Session captured to inbox ({capture_id[:8]}...).")
        logger.info("Listen session created capture %s", capture_id)

    def _transcription_worker(self) -> None:
        while self._running:
            try:
                segment = self._recorder.segment_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                text = self._whisper.transcribe(segment, self.settings.sample_rate)
                if text:
                    with self._transcript_lock:
                        self._session_transcript_parts.append(text.strip())
                    self._last_transcript = text.strip()
                    logger.info("Listen segment: %s", text.strip())
            except Exception:
                logger.exception("Listen segment transcription failed")
            finally:
                self._recorder.segment_queue.task_done()

    def _build_session_transcript(self) -> str:
        with self._transcript_lock:
            return "\n".join(part for part in self._session_transcript_parts if part).strip()

    def _save_session_audio(self, audio: np.ndarray) -> Path:
        self.settings.audio_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        path = self.settings.audio_dir / f"listen_{timestamp}.wav"
        sf.write(str(path), audio, self.settings.sample_rate)
        logger.info("Saved listen session audio: %s", path)
        return path

    def _submit_capture(self, transcript: str) -> str:
        url = f"{self.settings.capture_api_url.rstrip('/')}/api/ingest/text"
        response = httpx.post(
            url,
            json={"text": transcript, "sourceType": "listen"},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        return str(payload.get("id", "unknown"))

    def _write_recovery_file(self, transcript: str) -> Path:
        self.settings.recovery_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        path = self.settings.recovery_dir / f"listen-{timestamp}.txt"
        path.write_text(transcript, encoding="utf-8")
        return path

    def _update_tray_icon(self, recording: bool) -> None:
        if self._icon:
            self._icon.icon = _make_icon_image(recording=recording)
            self._icon.title = "CHA_OS Listen Mode - LISTENING" if recording else "CHA_OS Listen Mode"
            self._icon.update_menu()

    def _notify(self, title: str, message: str) -> None:
        if self._icon and hasattr(self._icon, "notify"):
            try:
                self._icon.notify(message, title)
                return
            except Exception:
                logger.debug("Tray notification unavailable", exc_info=True)
        logger.info("%s: %s", title, message)

    def _quit(self, icon: object = None, item: object = None) -> None:
        logger.info("Shutting down CHA_OS Listen Mode...")
        if self._session_active:
            self._stop_session()
        self._running = False
        keyboard.unhook_all_hotkeys()
        if self._icon:
            self._icon.stop()


def main() -> None:
    settings = ListenSettings()
    service = ListenService(settings)
    service.run()


if __name__ == "__main__":
    main()
