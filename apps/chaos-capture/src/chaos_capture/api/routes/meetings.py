"""Meeting recording endpoints — start, stop, transcribe."""
from __future__ import annotations

import uuid
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db, get_settings, get_whisper
from chaos_capture.audio.meeting_recorder import MeetingRecorder
from chaos_capture.domain.capture_item import CaptureItem
from chaos_capture.settings import Settings
from chaos_capture.storage.sqlite import Database
from chaos_capture.transcription.whisper_runner import WhisperRunner

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/meetings", tags=["meetings"])

# Active recordings keyed by meeting_id
_active: dict[str, _MeetingState] = {}


class _MeetingState:
    def __init__(self, meeting_id: str, title: str, speaker: str, capture_id: str, recorder: MeetingRecorder):
        self.meeting_id = meeting_id
        self.title = title
        self.speaker = speaker
        self.capture_id = capture_id
        self.recorder = recorder


class StartRequest(BaseModel):
    title: str
    speaker: str


class StartResponse(BaseModel):
    meeting_id: str
    capture_id: str
    title: str
    speaker: str
    system_audio: bool  # whether loopback recording started successfully


class StopResponse(BaseModel):
    meeting_id: str
    capture_id: str
    mic_path: str | None
    sys_path: str | None
    mic_transcript: str | None
    sys_transcript: str | None


@router.post("/start", response_model=StartResponse)
def start_meeting(
    req: StartRequest,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StartResponse:
    meeting_id = str(uuid.uuid4())
    audio_dir = settings.data_dir / "audio" / "meetings"

    recorder = MeetingRecorder(audio_dir)
    has_system = recorder.start()

    # Create a placeholder capture in the inbox immediately
    raw = f"Meeting: {req.title}\nWith: {req.speaker}\nID: {meeting_id}"
    capture = db.create_capture(raw, source_type="meeting")

    _active[meeting_id] = _MeetingState(
        meeting_id=meeting_id,
        title=req.title,
        speaker=req.speaker,
        capture_id=capture.id,
        recorder=recorder,
    )

    logger.info("Meeting started: %s — %s (system_audio=%s)", meeting_id, req.title, has_system)
    return StartResponse(
        meeting_id=meeting_id,
        capture_id=capture.id,
        title=req.title,
        speaker=req.speaker,
        system_audio=has_system,
    )


@router.post("/{meeting_id}/stop", response_model=StopResponse)
def stop_meeting(
    meeting_id: str,
    db: Database = Depends(get_db),
    whisper: WhisperRunner = Depends(get_whisper),
) -> StopResponse:
    state = _active.pop(meeting_id, None)
    if not state:
        raise HTTPException(status_code=404, detail="Meeting not found or already stopped")

    mic_path, sys_path = state.recorder.stop(state.title)

    # Transcribe both channels
    mic_transcript = _transcribe(mic_path, whisper)
    sys_transcript = _transcribe(sys_path, whisper)

    # Update the inbox capture with a preview
    preview = _build_preview(state.title, state.speaker, mic_transcript, sys_transcript)
    db.update_capture_raw(state.capture_id, preview)

    logger.info("Meeting stopped: %s — mic=%d chars, speaker=%d chars",
                meeting_id,
                len(mic_transcript or ""),
                len(sys_transcript or ""))

    return StopResponse(
        meeting_id=meeting_id,
        capture_id=state.capture_id,
        mic_path=str(mic_path) if mic_path else None,
        sys_path=str(sys_path) if sys_path else None,
        mic_transcript=mic_transcript,
        sys_transcript=sys_transcript,
    )


def _transcribe(path: "Path | None", whisper: WhisperRunner) -> str | None:
    if not path or not path.exists():
        return None
    import numpy as np
    import soundfile as sf
    audio, _ = sf.read(str(path), dtype="float32", always_2d=False)
    return whisper.transcribe(audio) or None


def _build_preview(title: str, speaker: str, mic: str | None, sys: str | None) -> str:
    lines = [f"Meeting: {title}", f"With: {speaker}", ""]
    if mic:
        preview = mic[:120] + ("…" if len(mic) > 120 else "")
        lines.append(f"Me: {preview}")
    if sys:
        preview = sys[:120] + ("…" if len(sys) > 120 else "")
        lines.append(f"{speaker}: {preview}")
    return "\n".join(lines)
