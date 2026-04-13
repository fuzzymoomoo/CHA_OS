"""Local LLM provider — calls Ollama's API for fast, free, private classification."""
from __future__ import annotations

import logging

import httpx

from chaos_brain.routing.base_provider import AIProvider

logger = logging.getLogger(__name__)


class LocalLlmProvider(AIProvider):
    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2:3b-instruct-q4_K_M",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model

    def name(self) -> str:
        return "local-llm"

    def is_available(self) -> bool:
        try:
            resp = httpx.get(f"{self._base_url}/api/tags", timeout=3)
            if resp.status_code != 200:
                return False
            # Check that our model is actually pulled
            models = resp.json().get("models", [])
            return any(m.get("name") == self._model or m.get("model") == self._model for m in models)
        except Exception:
            return False

    def complete(self, system_prompt: str, user_message: str) -> str:
        url = f"{self._base_url}/api/chat"
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "options": {
                "temperature": 0.3,
                "num_predict": 1024,
            },
        }

        resp = httpx.post(url, json=payload, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        return data.get("message", {}).get("content", "")
