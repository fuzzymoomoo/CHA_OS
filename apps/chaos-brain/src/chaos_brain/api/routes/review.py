from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from chaos_brain.api.dependencies import get_memory_service, get_router
from chaos_brain.memory.service import MemoryService
from chaos_brain.routing.provider_router import ProviderRouter

router = APIRouter(prefix="/api/review", tags=["review"])


class DailyReviewRequest(BaseModel):
    captures: list[str] = Field(default_factory=list)
    tasks: list[str] = Field(default_factory=list)


@router.post("/daily")
def daily_review(
    payload: DailyReviewRequest,
    ai: ProviderRouter = Depends(get_router),
    memory: MemoryService = Depends(get_memory_service),
) -> dict[str, list[str] | str]:
    memory_hits = memory.wake_up(
        topic="daily review",
        seeds=payload.tasks[:3] + payload.captures[:2],
        limit=4,
    )
    result = ai.daily_review(payload.captures, payload.tasks, memory.format_hits(memory_hits))
    body = [
        result["summary"],
        "",
        "Top Three:",
        *[f"- {item}" for item in result.get("topThree", [])],
    ]
    memory.write_review_artifact("daily-review", "CHA_OS Daily Review", "\n".join(body))
    return result
