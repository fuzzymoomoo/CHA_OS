from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db
from chaos_capture.domain.capture_item import CaptureItem
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/captures", tags=["captures"])


class UpdateClassificationRequest(BaseModel):
    aiType: str
    aiConfidence: float
    aiSummary: str
    status: str = "triaged"


@router.get("", response_model=list[CaptureItem])
def list_captures(limit: int = 50, include_archived: bool = False, db: Database = Depends(get_db)) -> list[CaptureItem]:
    return db.list_captures(limit=limit, include_archived=include_archived)


@router.get("/{capture_id}", response_model=CaptureItem)
def get_capture(capture_id: str, db: Database = Depends(get_db)) -> CaptureItem:
    item = db.get_capture(capture_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Capture not found")
    return item


@router.patch("/{capture_id}/classification", response_model=CaptureItem)
def update_capture_classification(
    capture_id: str,
    payload: UpdateClassificationRequest,
    db: Database = Depends(get_db),
) -> CaptureItem:
    item = db.update_capture_classification(
        capture_id,
        ai_type=payload.aiType,
        ai_confidence=payload.aiConfidence,
        ai_summary=payload.aiSummary,
        status=payload.status,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Capture not found")
    return item


@router.post("/{capture_id}/archive")
def archive_capture(capture_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.archive_capture(capture_id):
        raise HTTPException(status_code=404, detail="Capture not found")
    return {"ok": True}


@router.delete("/{capture_id}")
def delete_capture(capture_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.delete_capture(capture_id):
        raise HTTPException(status_code=404, detail="Capture not found")
    return {"ok": True}
