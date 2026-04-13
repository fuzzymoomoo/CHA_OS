from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db
from chaos_capture.domain.capture_item import NoteItem
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/notes", tags=["notes"])


class CreateNoteRequest(BaseModel):
    title: str
    content: str
    sourceCaptureId: str | None = None


@router.get("", response_model=list[NoteItem])
def list_notes(db: Database = Depends(get_db)) -> list[NoteItem]:
    return db.list_notes()


@router.get("/{note_id}", response_model=NoteItem)
def get_note(note_id: str, db: Database = Depends(get_db)) -> NoteItem:
    item = db.get_note(note_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Note not found")
    return item


@router.post("", response_model=NoteItem)
def create_note(payload: CreateNoteRequest, db: Database = Depends(get_db)) -> NoteItem:
    return db.create_note(
        title=payload.title.strip(),
        content=payload.content,
        source_capture_id=payload.sourceCaptureId,
    )


@router.delete("/{note_id}")
def delete_note(note_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.delete_note(note_id):
        raise HTTPException(status_code=404, detail="Note not found")
    return {"ok": True}
