"""OpenAI API provider — uses official API with an API key."""
from __future__ import annotations

import logging
import os

from chaos_brain.routing.base_provider import AIProvider

logger = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    def __init__(self, model: str | None = None) -> None:
        self._model = model or os.getenv("CHAOS_OPENAI_MODEL", "gpt-4o-mini")
        self._client = None

    def name(self) -> str:
        return "openai-api"

    def is_available(self) -> bool:
        return bool(os.getenv("OPENAI_API_KEY"))

    def complete(self, system_prompt: str, user_message: str) -> str:
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI()

        resp = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0.3,
            max_tokens=1024,
        )
        return resp.choices[0].message.content or ""
