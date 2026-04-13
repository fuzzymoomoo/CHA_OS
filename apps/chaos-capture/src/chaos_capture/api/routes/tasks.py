from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db
from chaos_capture.domain.capture_item import TaskDuplicateCandidate, TaskItem
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


class CreateTaskRequest(BaseModel):
    title: str
    notes: str | None = None
    sourceCaptureId: str | None = None
    dueHint: str | None = None


class ConsolidateTasksRequest(BaseModel):
    targetTaskId: str
    mergedTaskIds: list[str]


@router.get("", response_model=list[TaskItem])
def list_tasks(db: Database = Depends(get_db)) -> list[TaskItem]:
    return db.list_tasks()


@router.get("/{task_id}", response_model=TaskItem)
def get_task(task_id: str, db: Database = Depends(get_db)) -> TaskItem:
    item = db.get_task(task_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return item


@router.get("/{task_id}/duplicate-candidates", response_model=list[TaskDuplicateCandidate])
def get_duplicate_candidates(
    task_id: str,
    limit: int = Query(default=8, ge=1, le=25),
    soft: bool = Query(default=False),
    db: Database = Depends(get_db),
) -> list[TaskDuplicateCandidate]:
    item = db.get_task(task_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return db.find_task_duplicate_candidates(task_id, limit=limit, soft=soft)


@router.post("", response_model=TaskItem)
def create_task(payload: CreateTaskRequest, db: Database = Depends(get_db)) -> TaskItem:
    return db.create_task(
        title=payload.title.strip(),
        notes=payload.notes,
        source_capture_id=payload.sourceCaptureId,
        due_hint=payload.dueHint,
    )


@router.post("/consolidate", response_model=TaskItem)
def consolidate_tasks(payload: ConsolidateTasksRequest, db: Database = Depends(get_db)) -> TaskItem:
    item = db.consolidate_tasks(payload.targetTaskId, payload.mergedTaskIds)
    if item is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return item


@router.post("/{task_id}/complete")
def complete_task(task_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.complete_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True}


@router.delete("/{task_id}")
def delete_task(task_id: str, db: Database = Depends(get_db)) -> dict:
    if not db.delete_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True}
