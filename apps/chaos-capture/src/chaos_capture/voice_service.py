"""CHA_OS Voice Capture Service — system tray app with push-to-talk hotkey."""
from __future__ import annotations

import logging
import queue
import sys
import threading

import keyboard
import numpy as np
from PIL import Image, ImageDraw

from chaos_capture.audio.device_manager import DeviceManager
from chaos_capture.audio.recorder import Recorder
from chaos_capture.transcription.models import TranscriptionModelInfo
from chaos_capture.transcription.pipeline import TranscriptionPipeline
from chaos_capture.transcription.whisper_runner import WhisperRunner
from chaos_capture.voice_settings import VoiceSettings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("chaos.voice")


def _make_icon_image(recording: bool = False) -> Image.Image:
    """Generate a simple tray icon — green circle when idle, red when recording."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color = (220, 50, 50) if recording else (60, 180, 80)
    draw.ellipse([4, 4, size - 4, size - 4], fill=color)
    # Mic shape: simple rectangle + triangle
    cx, cy = size // 2, size // 2
    draw.rounded_rectangle([cx - 6, cy - 14, cx + 6, cy + 6], radius=4, fill="white")
    draw.arc([cx - 10, cy, cx + 10, cy + 14], start=0, end=180, fill="white", width=2)
    draw.line([cx, cy + 14, cx, cy + 20], fill="white", width=2)
    return img


class VoiceService:
    def __init__(self, settings: VoiceSettings | None = None) -> None:
        self.settings = settings or VoiceSettings()
        self._device_mgr = DeviceManager()
        self._recorder = Recorder(
            sample_rate=self.settings.sample_rate,
            channels=1,
        )
        self._whisper = WhisperRunner(
            TranscriptionModelInfo(
                model_size=self.settings.model_size,
                compute_type=self.settings.compute_type,
                device=self.settings.device,
            )
        )
        self._pipeline = TranscriptionPipeline(
            whisper=self._whisper,
            capture_api_url=self.settings.capture_api_url,
            audio_dir=self.settings.audio_dir,
        )
        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._last_transcript: str = ""
        self._running = False
        self._icon = None

    def run(self) -> None:
        """Start the voice service: load model, set up hotkey, show tray icon."""
        logger.info("CHA_OS Voice starting up...")

        # Validate audio device
        if not self._device_mgr.validate_device():
            logger.error("No valid audio input device found. Check your microphone settings.")
            sys.exit(1)

        default_dev = self._device_mgr.get_default_input()
        info = self._device_mgr.get_device_info(default_dev)
        logger.info("Using audio device: %s", info["name"])

        # Pre-load whisper model (takes a moment on first run)
        logger.info("Loading Whisper model (this may take a moment on first run)...")
        self._whisper.load_model()
        logger.info("Ready! Press %s to record.", self.settings.hotkey)

        self._running = True

        # Start transcription worker thread
        worker = threading.Thread(target=self._transcription_worker, daemon=True)
        worker.start()

        # Register hotkey
        keyboard.on_press_key(
            self.settings.hotkey.split("+")[-1],
            self._on_key_press,
            suppress=False,
        )
        keyboard.on_release_key(
            self.settings.hotkey.split("+")[-1],
            self._on_key_release,
            suppress=False,
        )

        # Run the tray icon (blocks on main thread)
        self._run_tray()

    def _run_tray(self) -> None:
        import pystray

        self._icon = pystray.Icon(
            name="chaos-voice",
            icon=_make_icon_image(recording=False),
            title="CHA_OS Voice",
            menu=pystray.Menu(
                pystray.MenuItem(
                    f"Push to Talk ({self.settings.hotkey})",
                    action=lambda: None,
                    enabled=False,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    lambda item: f"Last: {self._last_transcript[:60]}..." if self._last_transcript else "No captures yet",
                    action=lambda: None,
                    enabled=False,
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._quit),
            ),
        )
        self._icon.run()

    def _check_modifiers(self) -> bool:
        """Check that the modifier keys in the hotkey combo are held down."""
        parts = self.settings.hotkey.lower().split("+")
        modifiers = parts[:-1]  # everything except the last key
        for mod in modifiers:
            if mod == "ctrl" and not keyboard.is_pressed("ctrl"):
                return False
            if mod == "shift" and not keyboard.is_pressed("shift"):
                return False
            if mod == "alt" and not keyboard.is_pressed("alt"):
                return False
        return True

    def _update_tray_icon(self, recording: bool) -> None:
        if self._icon:
            self._icon.icon = _make_icon_image(recording=recording)
            self._icon.title = "CHA_OS Voice — RECORDING" if recording else "CHA_OS Voice"

    def _on_key_press(self, event: keyboard.KeyboardEvent) -> None:
        if not self._check_modifiers():
            return
        if not self._recorder.is_recording:
            logger.info("Recording...")
            self._recorder.start()
            self._update_tray_icon(True)

    def _on_key_release(self, event: keyboard.KeyboardEvent) -> None:
        if self._recorder.is_recording:
            audio = self._recorder.stop()
            self._update_tray_icon(False)
            if len(audio) > 0:
                duration = len(audio) / self.settings.sample_rate
                if duration < 0.3:
                    logger.info("Too short (%.1fs), ignoring", duration)
                    return
                logger.info("Queued %.1fs of audio for transcription", duration)
                self._audio_queue.put(audio)

    def _transcription_worker(self) -> None:
        """Background thread: picks audio off the queue, transcribes, sends to capture API."""
        while self._running:
            try:
                audio = self._audio_queue.get(timeout=1.0)
            except queue.Empty:
                continue

            try:
                text = self._pipeline.process_audio(
                    audio,
                    sample_rate=self.settings.sample_rate,
                    save_audio=self.settings.save_audio,
                    source_type="voice",
                )
                if text:
                    self._last_transcript = text
                    logger.info("Captured: %s", text)
            except Exception:
                logger.exception("Transcription failed")

    def _quit(self, icon: object = None, item: object = None) -> None:
        logger.info("Shutting down CHA_OS Voice...")
        self._running = False
        keyboard.unhook_all()
        if self._icon:
            self._icon.stop()


def main() -> None:
    settings = VoiceSettings()
    service = VoiceService(settings)
    service.run()


if __name__ == "__main__":
    main()
