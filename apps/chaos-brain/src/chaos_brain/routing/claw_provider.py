"""ChatGPT Claw provider — uses browser OAuth session token to call ChatGPT's backend API."""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

import httpx

from chaos_brain.routing.base_provider import AIProvider

logger = logging.getLogger(__name__)

CHATGPT_API = "https://chatgpt.com/backend-api/conversation"
AUTH_URL = "https://chatgpt.com/api/auth/session"


class ClawProvider(AIProvider):
    def __init__(self, token_path: Path | None = None, model: str = "auto") -> None:
        self._token_path = token_path or Path(__file__).resolve().parents[6] / "data" / "dev" / ".chatgpt_session"
        self._model = model
        self._access_token: str | None = None

    def name(self) -> str:
        return "chatgpt-claw"

    def is_available(self) -> bool:
        if self._access_token:
            return True
        return self._load_token() is not None

    def complete(self, system_prompt: str, user_message: str) -> str:
        token = self._get_access_token()
        if not token:
            raise RuntimeError("No ChatGPT session token available. Run authenticate() first.")

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        payload = {
            "action": "next",
            "messages": [
                {
                    "id": str(uuid.uuid4()),
                    "author": {"role": "system"},
                    "content": {"content_type": "text", "parts": [system_prompt]},
                },
                {
                    "id": str(uuid.uuid4()),
                    "author": {"role": "user"},
                    "content": {"content_type": "text", "parts": [user_message]},
                },
            ],
            "model": self._model,
            "parent_message_id": str(uuid.uuid4()),
        }

        try:
            with httpx.Client(timeout=60) as client:
                resp = client.post(CHATGPT_API, headers=headers, json=payload)

                if resp.status_code in (401, 403):
                    logger.warning("ChatGPT session expired (HTTP %d)", resp.status_code)
                    self._access_token = None
                    raise RuntimeError("ChatGPT session expired")

                resp.raise_for_status()
                return self._parse_sse_response(resp.text)

        except httpx.HTTPError as exc:
            logger.error("ChatGPT API error: %s", exc)
            raise

    def authenticate(self) -> None:
        """Interactive: print instructions for the user to paste their session token."""
        print("\n" + "=" * 60)
        print("CHA_OS — ChatGPT Authentication")
        print("=" * 60)
        print()
        print("1. Open https://chatgpt.com in your browser and log in")
        print("2. Open DevTools (F12) → Application → Cookies → chatgpt.com")
        print("3. Find the cookie named '__Secure-next-auth.session-token'")
        print("4. Copy its value and paste it below")
        print()
        token = input("Session token: ").strip()
        if token:
            self._save_token(token)
            self._access_token = None  # Will refresh from session token
            print("Token saved! Testing connection...")
            if self.is_available():
                print("Connected to ChatGPT successfully.")
            else:
                print("Warning: Could not validate token. It may still work.")
        else:
            print("No token provided.")

    def _get_access_token(self) -> str | None:
        if self._access_token:
            return self._access_token

        session_token = self._load_token()
        if not session_token:
            return None

        # Exchange session token for access token
        try:
            cookies = {"__Secure-next-auth.session-token": session_token}
            resp = httpx.get(AUTH_URL, cookies=cookies, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                self._access_token = data.get("accessToken")
                return self._access_token
            else:
                logger.warning("Failed to get access token: HTTP %d", resp.status_code)
                return None
        except Exception as exc:
            logger.warning("Failed to exchange session token: %s", exc)
            return None

    def _load_token(self) -> str | None:
        if self._token_path.exists():
            token = self._token_path.read_text(encoding="utf-8").strip()
            return token if token else None
        return None

    def _save_token(self, token: str) -> None:
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(token, encoding="utf-8")
        logger.info("Session token saved to %s", self._token_path)

    @staticmethod
    def _parse_sse_response(raw: str) -> str:
        """Parse ChatGPT's SSE stream to extract the final assistant message."""
        last_content = ""
        for line in raw.split("\n"):
            line = line.strip()
            if not line.startswith("data: "):
                continue
            data_str = line[6:]
            if data_str == "[DONE]":
                break
            try:
                data = json.loads(data_str)
                message = data.get("message", {})
                if message.get("author", {}).get("role") == "assistant":
                    parts = message.get("content", {}).get("parts", [])
                    if parts:
                        last_content = parts[0]
            except json.JSONDecodeError:
                continue
        return last_content
