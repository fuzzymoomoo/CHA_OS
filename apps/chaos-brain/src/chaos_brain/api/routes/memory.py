from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from chaos_brain.api.dependencies import get_memory_service
from chaos_brain.memory.service import MemoryService

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryHitDto(BaseModel):
    room: str
    source: str
    score: float | None = None
    excerpt: str


class WakeUpRequest(BaseModel):
    topic: str | None = None
    seeds: list[str] = Field(default_factory=list)
    limit: int = 5


class RelatedRequest(BaseModel):
    query: str
    room: str | None = None
    limit: int = 5


@router.get("/health")
def memory_health(memory: MemoryService = Depends(get_memory_service)) -> dict:
    return asdict(memory.health())


@router.post("/wake-up", response_model=list[MemoryHitDto])
def memory_wake_up(
    payload: WakeUpRequest,
    memory: MemoryService = Depends(get_memory_service),
) -> list[MemoryHitDto]:
    return [MemoryHitDto(**asdict(hit)) for hit in memory.wake_up(payload.topic, payload.seeds, payload.limit)]


@router.post("/related", response_model=list[MemoryHitDto])
def memory_related(
    payload: RelatedRequest,
    memory: MemoryService = Depends(get_memory_service),
) -> list[MemoryHitDto]:
    return [MemoryHitDto(**asdict(hit)) for hit in memory.related(payload.query, payload.room, payload.limit)]
