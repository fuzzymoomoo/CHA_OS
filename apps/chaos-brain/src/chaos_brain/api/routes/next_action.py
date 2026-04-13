from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from chaos_brain.api.dependencies import get_memory_service, get_router
from chaos_brain.memory.service import MemoryService
from chaos_brain.routing.provider_router import ProviderRouter

router = APIRouter(prefix="/api", tags=["next-action"])


class NextActionRequest(BaseModel):
    tasks: list[str] = Field(default_factory=list)


@router.post("/next-action")
def next_action(
    payload: NextActionRequest,
    ai: ProviderRouter = Depends(get_router),
    memory: MemoryService = Depends(get_memory_service),
) -> dict[str, str | None]:
    memory_hits = memory.wake_up(topic="next action", seeds=payload.tasks[:4], limit=4)
    result = ai.next_action(payload.tasks, memory.format_hits(memory_hits))
    body = [
        f"Next action: {result.get('nextAction') or '(none)'}",
        "",
        f"Reason: {result.get('reason') or '(none)'}",
    ]
    memory.write_review_artifact("next-action", "CHA_OS Next Action", "\n".join(body))
    return result
