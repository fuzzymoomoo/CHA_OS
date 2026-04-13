"""Email polling service — runs in background, creates captures from new emails."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from chaos_capture.email.imap_poller import ImapPoller
from chaos_capture.storage.sqlite import Database

logger = logging.getLogger(__name__)

CONFIG_FILENAME = ".email_config.json"


class EmailConfig:
    def __init__(
        self,
        username: str,
        app_password: str,
        poll_interval_minutes: int = 5,
        enabled: bool = True,
        allowed_senders: list[str] | None = None,
    ):
        self.username = username
        self.app_password = app_password
        self.poll_interval_minutes = poll_interval_minutes
        self.enabled = enabled
        self.allowed_senders: list[str] = allowed_senders or []

    def to_dict(self) -> dict:
        return {
            "username": self.username,
            "app_password": self.app_password,
            "poll_interval_minutes": self.poll_interval_minutes,
            "enabled": self.enabled,
            "allowed_senders": self.allowed_senders,
        }

    @staticmethod
    def from_dict(d: dict) -> "EmailConfig":
        return EmailConfig(
            username=d["username"],
            app_password=d["app_password"],
            poll_interval_minutes=d.get("poll_interval_minutes", 5),
            enabled=d.get("enabled", True),
            allowed_senders=d.get("allowed_senders", []),
        )


class EmailService:
    """Manages email config and runs the background polling loop."""

    def __init__(self, data_dir: Path, db: Database) -> None:
        self._data_dir = data_dir
        self._db = db
        self._config_path = data_dir / CONFIG_FILENAME
        self._state_path = data_dir / ".email_seen_uids.json"
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_poll: str | None = None
        self._last_count: int = 0

    # ── Config ────────────────────────────────────────────────────────────

    def load_config(self) -> EmailConfig | None:
        if not self._config_path.exists():
            return None
        try:
            return EmailConfig.from_dict(json.loads(self._config_path.read_text()))
        except Exception as exc:
            logger.warning("Failed to load email config: %s", exc)
            return None

    def save_config(self, config: EmailConfig) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._config_path.write_text(json.dumps(config.to_dict(), indent=2))
        logger.info("Email config saved for %s", config.username)

    def delete_config(self) -> None:
        if self._config_path.exists():
            self._config_path.unlink()

    def test_connection(self, username: str, app_password: str) -> bool:
        poller = ImapPoller(username, app_password, self._state_path)
        return poller.test_connection()

    # ── Status ─────────────────────────────────────────────────────────────

    def status(self) -> dict:
        config = self.load_config()
        return {
            "configured": config is not None,
            "enabled": config.enabled if config else False,
            "username": config.username if config else None,
            "poll_interval_minutes": config.poll_interval_minutes if config else 5,
            "running": self._thread is not None and self._thread.is_alive(),
            "last_poll": self._last_poll,
            "last_count": self._last_count,
            "allowed_senders": config.allowed_senders if config else [],
        }

    # ── Polling ────────────────────────────────────────────────────────────

    def poll_now(self) -> int:
        """Run one poll immediately. Returns number of new captures created."""
        config = self.load_config()
        if not config or not config.enabled:
            return 0
        return self._do_poll(config)

    def start(self) -> None:
        """Start background polling thread if email is configured."""
        config = self.load_config()
        if not config or not config.enabled:
            logger.info("Email polling not started (not configured or disabled)")
            return

        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="email-poller")
        self._thread.start()
        logger.info("Email polling started (every %d min) for %s", config.poll_interval_minutes, config.username)

    def stop(self) -> None:
        self._stop_event.set()

    def restart(self) -> None:
        self.stop()
        time.sleep(0.5)
        self.start()

    def _loop(self) -> None:
        config = self.load_config()
        if not config:
            return
        # Poll immediately on start
        self._do_poll(config)
        interval = config.poll_interval_minutes * 60
        while not self._stop_event.wait(timeout=interval):
            config = self.load_config()
            if not config or not config.enabled:
                break
            self._do_poll(config)

    def _do_poll(self, config: EmailConfig) -> int:
        try:
            from chaos_capture.calendar.ics_processor import parse_ics
            poller = ImapPoller(
                config.username, config.app_password,
                self._state_path, config.allowed_senders or None,
            )
            messages = poller.poll()
            count = 0
            cal_count = 0
            new_uids = []

            for msg in messages:
                if msg.has_calendar:
                    for ics_bytes in msg.ics_attachments:
                        try:
                            events = parse_ics(ics_bytes)
                            for ev in events:
                                self._db.upsert_work_calendar_event(ev)
                            cal_count += len(events)
                        except Exception as exc:
                            logger.warning("ICS parse error in UID %s: %s", msg.uid, exc)
                else:
                    # Regular email → inbox of doom
                    self._db.create_capture(msg.to_capture_text(), source_type="email")
                    count += 1

                new_uids.append(msg.uid)

            if new_uids:
                poller.mark_seen(new_uids)

            if count:
                logger.info("Created %d email capture(s)", count)
            if cal_count:
                logger.info("Updated %d work calendar event(s) from ICS", cal_count)

            from datetime import UTC, datetime
            self._last_poll = datetime.now(UTC).isoformat()
            self._last_count = count
            return count
        except Exception as exc:
            logger.error("Email poll failed: %s", exc)
            return 0
