"""Persistent store for Google OAuth credentials pushed from the VS Code extension."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)


@dataclass
class GoogleCredentials:
    access_token: str
    refresh_token: str | None
    client_id: str
    client_secret: str
    expires_at: float  # epoch seconds


class GoogleTokenStore:
    def __init__(self, data_dir: Path | None = None) -> None:
        self._creds: GoogleCredentials | None = None
        self._lock = threading.Lock()
        self._token_path: Path | None = None
        if data_dir:
            self._token_path = data_dir / ".google_token.json"
            self._load_from_disk()

    # ── Persistence ───────────────────────────────────────────────────────

    def _load_from_disk(self) -> None:
        if not self._token_path or not self._token_path.exists():
            return
        try:
            data = json.loads(self._token_path.read_text())
            self._creds = GoogleCredentials(**data)
            log.info("Loaded Google credentials from disk")
        except Exception as exc:
            log.warning("Could not load Google token from disk: %s", exc)

    def _save_to_disk(self) -> None:
        if not self._token_path or not self._creds:
            return
        try:
            self._token_path.parent.mkdir(parents=True, exist_ok=True)
            self._token_path.write_text(json.dumps(asdict(self._creds)))
        except Exception as exc:
            log.warning("Could not save Google token to disk: %s", exc)

    # ── Public API ────────────────────────────────────────────────────────

    def set_credentials(self, creds: GoogleCredentials) -> None:
        with self._lock:
            self._creds = creds
            self._save_to_disk()

    def get_access_token(self) -> str | None:
        """Return a valid access token, refreshing if needed. Returns None if unavailable."""
        with self._lock:
            if self._creds is None:
                return None

            # Still valid (with 60s buffer)
            if self._creds.expires_at > time.time() + 60:
                return self._creds.access_token

            # Try refresh
            if not self._creds.refresh_token:
                return None

            refreshed = self._refresh(self._creds)
            if refreshed:
                self._creds = refreshed
                self._save_to_disk()
                return refreshed.access_token

            return None

    @staticmethod
    def _refresh(creds: GoogleCredentials) -> GoogleCredentials | None:
        try:
            resp = httpx.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": creds.refresh_token,
                    "client_id": creds.client_id,
                    "client_secret": creds.client_secret,
                },
                timeout=15,
            )
            if resp.status_code != 200:
                log.warning("Google token refresh failed: %s", resp.text)
                return None
            data = resp.json()
            return GoogleCredentials(
                access_token=data["access_token"],
                refresh_token=data.get("refresh_token", creds.refresh_token),
                client_id=creds.client_id,
                client_secret=creds.client_secret,
                expires_at=time.time() + data.get("expires_in", 3600),
            )
        except Exception as exc:
            log.warning("Google token refresh error: %s", exc)
            return None

    @property
    def has_credentials(self) -> bool:
        with self._lock:
            return self._creds is not None
