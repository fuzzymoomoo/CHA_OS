"""Settings routes — list available models and update provider configuration."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

import httpx

from chaos_brain.api.dependencies import get_settings, get_router, _rebuild_router
from chaos_brain.settings import Settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


class OllamaModel(BaseModel):
    name: str
    size: int
    parameter_size: str
    family: str


class ProviderConfig(BaseModel):
    provider_priority: list[str]
    local_llm_model: str
    local_llm_url: str
    claude_enabled: bool


@router.get("/ollama-models")
def list_ollama_models(settings: Settings = Depends(get_settings)) -> list[OllamaModel]:
    """List all models currently pulled in Ollama."""
    try:
        resp = httpx.get(f"{settings.local_llm_url}/api/tags", timeout=5)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        return [
            OllamaModel(
                name=m["name"],
                size=m.get("size", 0),
                parameter_size=m.get("details", {}).get("parameter_size", "unknown"),
                family=m.get("details", {}).get("family", "unknown"),
            )
            for m in models
        ]
    except Exception:
        return []


@router.get("/provider-config")
def get_provider_config(settings: Settings = Depends(get_settings)) -> ProviderConfig:
    """Get current provider configuration."""
    return ProviderConfig(
        provider_priority=settings.provider_priority,
        local_llm_model=settings.local_llm_model,
        local_llm_url=settings.local_llm_url,
        claude_enabled="claude-cli" in settings.provider_priority,
    )


@router.put("/provider-config")
def update_provider_config(
    config: ProviderConfig,
    settings: Settings = Depends(get_settings),
) -> ProviderConfig:
    """Update provider configuration and rebuild the router."""
    settings.local_llm_model = config.local_llm_model
    settings.local_llm_url = config.local_llm_url
    settings.provider_priority = config.provider_priority
    settings.save()

    # Rebuild the router with new settings
    _rebuild_router()

    return config
