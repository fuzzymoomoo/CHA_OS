from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from chaos_brain.api.dependencies import get_router
from chaos_brain.routing.provider_router import ProviderRouter

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


class TaskSnapshot(BaseModel):
    id: str
    title: str
    notes: str | None = None
    dueHint: str | None = None
    sourceCaptureIds: list[str] = Field(default_factory=list)


class TaskDedupeReviewRequest(BaseModel):
    focusTask: TaskSnapshot
    candidates: list[TaskSnapshot] = Field(default_factory=list)


class TaskDedupeSuggestion(BaseModel):
    taskId: str
    confidence: float
    reason: str


@router.post("/dedupe-review", response_model=list[TaskDedupeSuggestion])
def review_task_duplicates(
    payload: TaskDedupeReviewRequest,
    ai: ProviderRouter = Depends(get_router),
) -> list[TaskDedupeSuggestion]:
    suggestions = ai.review_task_duplicates(
        payload.focusTask.model_dump(),
        [candidate.model_dump() for candidate in payload.candidates],
    )
    return [TaskDedupeSuggestion(**item) for item in suggestions]
