from __future__ import annotations

import io
import logging

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db, get_whisper
from chaos_capture.domain.capture_item import CaptureItem
from chaos_capture.storage.sqlite import Database
from chaos_capture.transcription.whisper_runner import WhisperRunner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

# Audio formats soundfile can handle natively (no ffmpeg needed)
SUPPORTED_AUDIO_TYPES = {
    "audio/wav", "audio/wave", "audio/x-wav",
    "audio/ogg", "audio/flac", "audio/x-flac",
    "audio/aiff", "audio/x-aiff",
}


class IngestTextRequest(BaseModel):
    text: str
    sourceType: str = "text"


@router.post("/text", response_model=CaptureItem)
def ingest_text(payload: IngestTextRequest, db: Database = Depends(get_db)) -> CaptureItem:
    return db.create_capture(payload.text.strip(), source_type=payload.sourceType)


@router.post("/audio", response_model=CaptureItem)
async def ingest_audio(
    file: UploadFile = File(...),
    db: Database = Depends(get_db),
    whisper: WhisperRunner = Depends(get_whisper),
) -> CaptureItem:
    """Accept an audio file from a phone/external source, transcribe it, and add to inbox.

    Supported formats: wav, ogg, flac, aiff.
    For m4a/mp3 support, ffmpeg must be installed on the server.
    """
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty audio file")

    try:
        audio, sample_rate = _load_audio(raw)
    except Exception as exc:
        logger.error("Failed to decode audio: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=f"Could not decode audio file. Supported formats: wav, ogg, flac. Error: {exc}"
        ) from exc

    # Resample to 16 kHz if needed (Whisper requirement)
    if sample_rate != 16_000:
        audio = _resample(audio, sample_rate, 16_000)

    transcript = whisper.transcribe(audio, 16_000)
    if not transcript:
        raise HTTPException(status_code=422, detail="No speech detected in audio")

    logger.info("Phone audio transcribed: %d chars", len(transcript))
    return db.create_capture(transcript, source_type="voice")


def _load_audio(raw: bytes) -> tuple[np.ndarray, int]:
    """Load raw audio bytes into a float32 mono numpy array."""
    buf = io.BytesIO(raw)

    # Try soundfile first (wav, ogg, flac, aiff)
    try:
        data, sr = sf.read(buf, dtype="float32", always_2d=False)
        # Mix down to mono if stereo
        if data.ndim == 2:
            data = data.mean(axis=1)
        return data, sr
    except Exception:
        pass

    # Try ffmpeg via subprocess as fallback (handles m4a, mp3, aac)
    buf.seek(0)
    return _load_via_ffmpeg(raw)


def _load_via_ffmpeg(raw: bytes) -> tuple[np.ndarray, int]:
    """Decode audio via ffmpeg pipe — handles m4a, mp3, aac if ffmpeg is installed."""
    import shutil
    import subprocess

    if not shutil.which("ffmpeg"):
        raise RuntimeError(
            "Unsupported audio format. Install ffmpeg on the server to support m4a/mp3/aac, "
            "or send wav/ogg/flac instead."
        )

    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", "pipe:0",
            "-f", "f32le", "-ar", "16000", "-ac", "1",
            "pipe:1",
        ],
        input=raw,
        capture_output=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg error: {proc.stderr.decode()[:200]}")

    audio = np.frombuffer(proc.stdout, dtype=np.float32)
    return audio, 16_000


def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Simple linear resampling to target sample rate."""
    if orig_sr == target_sr:
        return audio
    target_len = int(len(audio) * target_sr / orig_sr)
    return np.interp(
        np.linspace(0, len(audio) - 1, target_len),
        np.arange(len(audio)),
        audio,
    ).astype(np.float32)
