from __future__ import annotations

import logging
from functools import lru_cache

from chaos_brain.routing.base_provider import AIProvider
from chaos_brain.memory.service import MemoryService
from chaos_brain.routing.provider_router import ProviderRouter
from chaos_brain.settings import Settings

logger = logging.getLogger(__name__)

# Mutable holder so we can rebuild
_router_instance: ProviderRouter | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.load_persisted()
    return s


def get_router() -> ProviderRouter:
    global _router_instance
    if _router_instance is None:
        settings = get_settings()
        providers = _build_providers(settings)
        _router_instance = ProviderRouter(providers)
        available = _router_instance.get_available_providers()
        logger.info("AI providers available: %s", available)
    return _router_instance


@lru_cache(maxsize=1)
def get_memory_service() -> MemoryService:
    return MemoryService(get_settings())


def _rebuild_router() -> None:
    """Rebuild the router after settings change."""
    global _router_instance
    settings = get_settings()
    providers = _build_providers(settings)
    _router_instance = ProviderRouter(providers)
    available = _router_instance.get_available_providers()
    logger.info("Router rebuilt. AI providers available: %s", available)


def _build_providers(settings: Settings) -> list[AIProvider]:
    """Build provider instances in the configured priority order."""
    from chaos_brain.routing.claw_provider import ClawProvider
    from chaos_brain.routing.claude_cli_provider import ClaudeCliProvider
    from chaos_brain.routing.heuristic_provider import HeuristicProvider
    from chaos_brain.routing.local_llm_provider import LocalLlmProvider
    from chaos_brain.routing.openai_provider import OpenAIProvider

    registry: dict[str, AIProvider] = {
        "chatgpt-claw": ClawProvider(
            token_path=settings.chatgpt_token_path,
            model=settings.chatgpt_model,
        ),
        "openai-api": OpenAIProvider(),
        "local-llm": LocalLlmProvider(
            base_url=settings.local_llm_url,
            model=settings.local_llm_model,
        ),
        "claude-cli": ClaudeCliProvider(),
        "heuristic": HeuristicProvider(),
    }

    ordered = []
    for name in settings.provider_priority:
        name = name.strip()
        if name in registry:
            ordered.append(registry[name])

    # Always include heuristic as last resort
    if not any(isinstance(p, HeuristicProvider) for p in ordered):
        ordered.append(registry["heuristic"])

    return ordered
