from __future__ import annotations

import logging

import numpy as np

from chaos_capture.transcription.models import TranscriptionModelInfo

logger = logging.getLogger(__name__)


class WhisperRunner:
    def __init__(self, model_info: TranscriptionModelInfo | None = None) -> None:
        self.model_info = model_info or TranscriptionModelInfo()
        self._model = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load_model(self) -> None:
        if self._model is not None:
            return
        from faster_whisper import WhisperModel

        logger.info(
            "Loading Whisper model: %s (device=%s, compute=%s)",
            self.model_info.model_size,
            self.model_info.device,
            self.model_info.compute_type,
        )
        self._model = WhisperModel(
            self.model_info.model_size,
            device=self.model_info.device,
            compute_type=self.model_info.compute_type,
        )
        logger.info("Whisper model loaded successfully")

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16_000) -> str:
        if self._model is None:
            self.load_model()

        if len(audio) == 0:
            return ""

        # faster-whisper expects float32 mono audio at 16kHz
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        segments, info = self._model.transcribe(
            audio,
            beam_size=5,
            language="en",
            vad_filter=True,
        )

        text = " ".join(segment.text.strip() for segment in segments)
        logger.info("Transcribed %.1fs audio → %d chars", info.duration, len(text))
        return text.strip()
