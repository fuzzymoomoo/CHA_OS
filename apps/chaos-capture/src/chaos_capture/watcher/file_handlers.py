"""File-type handlers for the folder watcher — each returns capture text or calendar events."""

from __future__ import annotations

import csv
import email
import io
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)


# ── Text / generic ────────────────────────────────────────────────────────────

def handle_text(path: Path) -> str:
    """Read a plain text file and return it as capture text."""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return f"[File drop: {path.name}]\n{text}"


# ── EML (email message) ──────────────────────────────────────────────────────

def handle_eml(path: Path) -> str:
    """Parse a .eml file and return formatted capture text."""
    raw = path.read_bytes()
    msg = email.message_from_bytes(raw)
    sender = msg.get("From", "unknown")
    date = msg.get("Date", "")
    subject = msg.get("Subject", "(no subject)")
    body = _extract_email_body(msg)
    return f"Email from {sender} [{date}]\nSubject: {subject}\n\n{body}"


def _extract_email_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", errors="replace")
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="replace")
    return ""


def extract_ics_from_eml(path: Path) -> list[bytes]:
    """Extract .ics attachments from an .eml file."""
    raw = path.read_bytes()
    msg = email.message_from_bytes(raw)
    ics_parts: list[bytes] = []
    for part in msg.walk():
        ct = part.get_content_type()
        fn = part.get_filename() or ""
        if ct in ("text/calendar", "application/ics") or fn.lower().endswith(".ics"):
            payload = part.get_payload(decode=True)
            if payload:
                ics_parts.append(payload)
    return ics_parts


# ── Spreadsheet (CSV / XLSX) — single-column rows as inbox items ──────────

def handle_spreadsheet(path: Path) -> list[str]:
    """Return a list of inbox-of-doom items from a spreadsheet (one per row)."""
    ext = path.suffix.lower()
    if ext == ".csv":
        return _read_csv(path)
    elif ext in (".xlsx", ".xls"):
        return _read_xlsx(path)
    return []


def _read_csv(path: Path) -> list[str]:
    items: list[str] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        val = row[0].strip() if row else ""
        if val:
            items.append(val)
    return items


def _read_xlsx(path: Path) -> list[str]:
    try:
        from openpyxl import load_workbook
    except ImportError:
        log.warning("openpyxl not installed — cannot read .xlsx files")
        return []
    items: list[str] = []
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    if ws is None:
        return items
    for row in ws.iter_rows(min_col=1, max_col=1, values_only=True):
        val = str(row[0]).strip() if row[0] is not None else ""
        if val:
            items.append(val)
    wb.close()
    return items


# ── Audio — transcribe via Whisper ────────────────────────────────────────────

AUDIO_SAMPLE_RATE = 16_000  # Whisper expects 16 kHz mono float32


def _decode_with_ffmpeg(path: Path) -> "np.ndarray":
    """Use ffmpeg to decode any audio format to 16 kHz mono float32 PCM."""
    import subprocess
    import numpy as np

    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", str(path),
        "-ac", "1",          # mono
        "-ar", str(AUDIO_SAMPLE_RATE),  # 16 kHz
        "-f", "f32le",       # raw 32-bit float little-endian
        "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=300)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.decode('utf-8', errors='replace')}")
    return np.frombuffer(result.stdout, dtype=np.float32)


def handle_audio(path: Path, whisper) -> str:
    """Transcribe an audio file using ffmpeg + Whisper. Supports all ffmpeg-decodable formats."""
    import numpy as np

    data = _decode_with_ffmpeg(path)
    if data.size == 0:
        raise RuntimeError("ffmpeg produced no audio data")

    if not whisper.is_loaded:
        whisper.load_model()
    transcript = whisper.transcribe(data, AUDIO_SAMPLE_RATE)
    return f"[Audio transcription: {path.name}]\n{transcript}"


# ── PST — extract emails and calendar items ──────────────────────────────────

def handle_pst(path: Path) -> tuple[list[str], list[bytes]]:
    """
    Parse a PST file.
    Returns (email_texts, ics_bytes_list).
    email_texts: formatted strings for inbox of doom
    ics_bytes: raw ICS data for calendar events
    """
    try:
        import pypff
    except ImportError:
        log.warning("libpff-python not installed — cannot read .pst files")
        return [], []

    emails: list[str] = []
    ics_list: list[bytes] = []

    pst = pypff.file()
    pst.open(str(path))
    root = pst.get_root_folder()
    _walk_pst_folder(root, emails, ics_list)
    pst.close()

    return emails, ics_list


def _walk_pst_folder(folder, emails: list[str], ics_list: list[bytes]) -> None:
    """Recursively walk PST folders, collecting emails and calendar items."""
    import pypff

    folder_name = (folder.name or "").lower()

    for i in range(folder.number_of_sub_messages):
        try:
            msg = folder.get_sub_message(i)
        except Exception:
            continue

        subject = msg.subject or "(no subject)"
        sender = msg.sender_name or "unknown"
        body = msg.plain_text_body
        if body:
            body = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else body
        else:
            body = ""

        # Determine the delivery time
        delivery = msg.delivery_time
        date_str = delivery.isoformat() if delivery else ""

        if "calendar" in folder_name:
            # Calendar item — build a minimal ICS
            ics = _pst_calendar_to_ics(msg, subject, date_str, body)
            if ics:
                ics_list.append(ics)
        else:
            # Email — format for inbox
            text = f"Email from {sender} [{date_str}]\nSubject: {subject}\n\n{body}"
            if text.strip():
                emails.append(text)

    # Recurse into subfolders
    for i in range(folder.number_of_sub_folders):
        try:
            sub = folder.get_sub_folder(i)
            _walk_pst_folder(sub, emails, ics_list)
        except Exception:
            continue


def _pst_calendar_to_ics(msg, subject: str, date_str: str, body: str) -> bytes | None:
    """Convert a PST calendar message to minimal ICS bytes."""
    if not date_str:
        return None

    try:
        start = datetime.fromisoformat(date_str)
    except ValueError:
        return None

    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)

    uid = f"pst-{hash(subject + date_str)}@chaos"
    dtstart = start.strftime("%Y%m%dT%H%M%SZ")
    # Default 1 hour duration
    from datetime import timedelta
    end = start + timedelta(hours=1)
    dtend = end.strftime("%Y%m%dT%H%M%SZ")

    ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "METHOD:PUBLISH\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"SUMMARY:{subject}\r\n"
        f"DTSTART:{dtstart}\r\n"
        f"DTEND:{dtend}\r\n"
        f"DESCRIPTION:{body[:500]}\r\n"
        "STATUS:CONFIRMED\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    return ics.encode("utf-8")
