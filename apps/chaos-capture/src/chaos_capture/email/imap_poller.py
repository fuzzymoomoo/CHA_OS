"""Gmail IMAP poller — fetches new emails and creates CaptureItems."""
from __future__ import annotations

import email
import imaplib
import json
import logging
import re
from datetime import UTC, datetime
from email.header import decode_header as _decode_header
from email.utils import parsedate_to_datetime
from pathlib import Path

logger = logging.getLogger(__name__)

GMAIL_HOST = "imap.gmail.com"
GMAIL_PORT = 993


def _decode(value: str | bytes | None) -> str:
    """Decode an RFC2047-encoded header value to a plain string."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    parts = []
    for fragment, charset in _decode_header(value):
        if isinstance(fragment, bytes):
            parts.append(fragment.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(fragment)
    return "".join(parts)


def _extract_body(msg: email.message.Message) -> str:
    """Pull plain-text body from a (possibly multipart) email message."""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            disp = str(part.get("Content-Disposition", ""))
            if ct == "text/plain" and "attachment" not in disp:
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace") if payload else ""
    else:
        payload = msg.get_payload(decode=True)
        charset = msg.get_content_charset() or "utf-8"
        return payload.decode(charset, errors="replace") if payload else ""
    return ""


def _extract_sender_address(raw: str) -> str:
    """Pull the bare email address out of 'Name <addr>' or 'addr'."""
    m = re.search(r"<([^>]+)>", raw)
    return (m.group(1) if m else raw).strip().lower()


def _extract_ics_attachments(msg: email.message.Message) -> list[bytes]:
    """Return raw bytes for any ICS/calendar parts in the message."""
    results = []
    for part in msg.walk():
        ct = part.get_content_type()
        filename = (part.get_filename() or "").lower()
        if ct in ("text/calendar", "application/ics") or filename.endswith(".ics"):
            payload = part.get_payload(decode=True)
            if payload:
                results.append(payload)
    return results


class EmailMessage:
    """A decoded email message ready for ingestion."""

    def __init__(
        self,
        uid: str,
        subject: str,
        sender: str,
        date: str,
        body: str,
        message_id: str,
        ics_attachments: list[bytes] | None = None,
    ):
        self.uid = uid
        self.subject = subject
        self.sender = sender
        self.date = date
        self.body = body
        self.message_id = message_id
        self.ics_attachments: list[bytes] = ics_attachments or []

    @property
    def has_calendar(self) -> bool:
        return bool(self.ics_attachments)

    def _formatted_date(self) -> str:
        """Return a short human-readable date, e.g. '24 Mar 2026 14:30'."""
        try:
            dt = parsedate_to_datetime(self.date)
            return f"{dt.day} {dt.strftime('%b %Y %H:%M')}"
        except Exception:
            return self.date  # fall back to raw string

    def to_capture_text(self) -> str:
        """Format as a readable capture for the inbox."""
        date_str = self._formatted_date()
        preview = self.body.strip()[:300].replace("\r\n", " ").replace("\n", " ")
        if len(self.body.strip()) > 300:
            preview += "…"
        return (
            f"Email from {self.sender} [{date_str}]\n"
            f"Subject: {self.subject}\n"
            f"Received: {date_str}\n\n"
            f"{preview}"
        )


class ImapPoller:
    """Connects to Gmail via IMAP and fetches unprocessed emails.

    Tracks the highest UID it has ever imported. On each poll it only fetches
    emails with a UID strictly greater than that watermark, so polling always
    moves forward in time and never re-visits old messages.

    If ``allowed_senders`` is non-empty, only emails whose From address
    (bare address, case-insensitive) appears in that list are returned.
    """

    def __init__(
        self,
        username: str,
        app_password: str,
        state_path: Path,
        allowed_senders: list[str] | None = None,
    ) -> None:
        self._username = username
        self._app_password = app_password
        self._state_path = state_path
        self._max_uid: int = self._load_max_uid()
        self._allowed = {a.strip().lower() for a in (allowed_senders or []) if a.strip()}

    def poll(self, folder: str = "INBOX", max_fetch: int = 20) -> list[EmailMessage]:
        """Return new emails with UIDs greater than the last watermark."""
        try:
            with imaplib.IMAP4_SSL(GMAIL_HOST, GMAIL_PORT) as mail:
                mail.login(self._username, self._app_password)
                mail.select(folder, readonly=True)

                status, data = mail.uid("search", None, "UNSEEN")
                if status != "OK" or not data[0]:
                    return []

                all_uids = [u.decode() for u in data[0].split()]
                new_uids = [u for u in all_uids if int(u) > self._max_uid]

                if not new_uids:
                    return []

                to_fetch = new_uids[:max_fetch]
                messages = []

                for uid in to_fetch:
                    try:
                        msg = self._fetch_one(mail, uid)
                        if msg and self._sender_allowed(msg.sender):
                            messages.append(msg)
                    except Exception as exc:
                        logger.warning("Failed to fetch UID %s: %s", uid, exc)

                logger.info(
                    "Email poll: %d matching message(s) from Gmail (whitelist: %s)",
                    len(messages),
                    ", ".join(sorted(self._allowed)) or "all",
                )
                return messages

        except imaplib.IMAP4.error as exc:
            logger.error("IMAP error: %s", exc)
            raise

    def _sender_allowed(self, sender: str) -> bool:
        """Return True if sender passes the whitelist (empty list = allow all)."""
        if not self._allowed:
            return True
        return _extract_sender_address(sender) in self._allowed

    def mark_seen(self, uids: list[str]) -> None:
        """Advance the watermark to the highest UID in this batch."""
        if not uids:
            return
        new_max = max(int(u) for u in uids)
        if new_max > self._max_uid:
            self._max_uid = new_max
            self._save_max_uid()

    def test_connection(self) -> bool:
        """Return True if credentials are valid."""
        try:
            with imaplib.IMAP4_SSL(GMAIL_HOST, GMAIL_PORT) as mail:
                mail.login(self._username, self._app_password)
                return True
        except Exception:
            return False

    def _fetch_one(self, mail: imaplib.IMAP4_SSL, uid: str) -> EmailMessage | None:
        status, data = mail.uid("fetch", uid, "(RFC822)")
        if status != "OK" or not data or data[0] is None:
            return None

        raw = data[0][1]
        if not isinstance(raw, bytes):
            return None

        msg = email.message_from_bytes(raw)
        subject = _decode(msg.get("Subject", "(no subject)"))
        sender = _decode(msg.get("From", "unknown"))
        date = msg.get("Date", "")
        message_id = msg.get("Message-ID", uid)
        body = _extract_body(msg)

        # Strip reply chains for brevity
        body = re.split(r"\n--\s*\n|On .+ wrote:", body, maxsplit=1)[0].strip()
        ics = _extract_ics_attachments(msg)

        return EmailMessage(
            uid=uid, subject=subject, sender=sender, date=date,
            body=body, message_id=message_id, ics_attachments=ics,
        )

    def _load_max_uid(self) -> int:
        """Load the UID watermark. Migrates gracefully from the old set-based format."""
        if not self._state_path.exists():
            return 0
        try:
            data = json.loads(self._state_path.read_text())
            if isinstance(data, dict):
                return int(data.get("max_uid", 0))
            # Migrate from old list-of-UIDs format
            if isinstance(data, list) and data:
                numeric = [int(u) for u in data if str(u).isdigit()]
                migrated = max(numeric) if numeric else 0
                self._max_uid = migrated
                self._save_max_uid()  # rewrite in new format
                return migrated
        except Exception:
            pass
        return 0

    def _save_max_uid(self) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        self._state_path.write_text(json.dumps({"max_uid": self._max_uid}))
