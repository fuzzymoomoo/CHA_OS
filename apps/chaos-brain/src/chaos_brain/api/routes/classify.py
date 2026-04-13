from fastapi import APIRouter, Depends
from pydantic import BaseModel

from chaos_brain.api.dependencies import get_router
from chaos_brain.domain.structured_outputs import ClassificationResult
from chaos_brain.routing.provider_router import ProviderRouter

router = APIRouter(prefix="/api", tags=["classify"])


class ClassifyRequest(BaseModel):
    captureId: str
    text: str
    sourceType: str | None = None


@router.post("/classify", response_model=ClassificationResult)
def classify(
    payload: ClassifyRequest,
    ai: ProviderRouter = Depends(get_router),
) -> ClassificationResult:
    return ai.classify_capture(payload.captureId, payload.text, source_type=payload.sourceType)


@router.get("/providers")
def list_providers(ai: ProviderRouter = Depends(get_router)) -> dict:
    return {
        "active": ai.get_active_provider(),
        "available": ai.get_available_providers(),
    }
