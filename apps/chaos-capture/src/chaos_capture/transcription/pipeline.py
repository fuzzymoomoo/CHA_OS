from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np
import soundfile as sf

from chaos_capture.transcription.whisper_runner import WhisperRunner

logger = logging.getLogger(__name__)


class TranscriptionPipeline:
    def __init__(
        self,
        whisper: WhisperRunner,
        capture_api_url: str = "http://127.0.0.1:8765",
        audio_dir: Path | None = None,
    ) -> None:
        self.whisper = whisper
        self.capture_api_url = capture_api_url.rstrip("/")
        self.audio_dir = audio_dir

    def process_audio(
        self,
        audio: np.ndarray,
        sample_rate: int = 16_000,
        save_audio: bool = True,
        source_type: str = "voice",
    ) -> str:
        if len(audio) == 0:
            logger.warning("Empty audio buffer, skipping")
            return ""

        # Save wav file
        if save_audio and self.audio_dir:
            self._save_wav(audio, sample_rate)

        # Transcribe
        text = self.whisper.transcribe(audio, sample_rate)
        if not text:
            logger.info("No speech detected in audio")
            return ""

        # POST to capture service
        self._send_to_capture(text, source_type)
        return text

    def _save_wav(self, audio: np.ndarray, sample_rate: int) -> Path:
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        path = self.audio_dir / f"capture_{timestamp}.wav"
        sf.write(str(path), audio, sample_rate)
        logger.info("Saved audio: %s", path)
        return path

    def _send_to_capture(self, text: str, source_type: str) -> None:
        url = f"{self.capture_api_url}/api/ingest/text"
        try:
            resp = httpx.post(url, json={"text": text, "sourceType": source_type}, timeout=10)
            resp.raise_for_status()
            logger.info("Capture created: %s", resp.json().get("id", "?"))
        except httpx.HTTPError as exc:
            logger.error("Failed to send capture: %s", exc)
