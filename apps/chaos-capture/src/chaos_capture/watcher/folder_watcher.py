"""Folder watcher — monitors a drop folder and routes files to the right handler."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from chaos_capture.storage.sqlite import Database

log = logging.getLogger(__name__)

WATCH_DIR = Path(r"C:\Public\CHA_OS_IN")
POLL_SECONDS = 5
PROCESSED_FILENAME = ".folder_watcher_seen.json"

# File extension → handler category
TEXT_EXTS = {".txt", ".md"}
EML_EXTS = {".eml", ".msg"}
SPREADSHEET_EXTS = {".csv", ".xlsx", ".xls"}
AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".webm", ".opus", ".mp4", ".mov", ".mkv", ".avi", ".3gp", ".amr"}
CALENDAR_EXTS = {".ics"}
PST_EXTS = {".pst"}


class FolderWatcher:
    """Watches a drop folder and ingests files into CHA_OS."""

    def __init__(self, db: Database, data_dir: Path, whisper=None) -> None:
        self._db = db
        self._data_dir = data_dir
        self._whisper = whisper
        self._seen_path = data_dir / PROCESSED_FILENAME
        self._seen: set[str] = self._load_seen()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_scan: str | None = None
        self._total_processed = 0

    # ── State persistence ──────────────────────────────────────────────────

    def _load_seen(self) -> set[str]:
        if self._seen_path.exists():
            try:
                return set(json.loads(self._seen_path.read_text()))
            except Exception:
                pass
        return set()

    def _save_seen(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        # Keep only last 5000 entries to avoid unbounded growth
        trimmed = sorted(self._seen)[-5000:]
        self._seen = set(trimmed)
        self._seen_path.write_text(json.dumps(trimmed))

    def _file_key(self, path: Path) -> str:
        """Unique key for a file: name + size + ctime + mtime.
        ctime changes on Windows when a file is created/copied, even if mtime is preserved."""
        stat = path.stat()
        return f"{path.name}|{stat.st_size}|{stat.st_ctime_ns}|{stat.st_mtime_ns}"

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if not WATCH_DIR.exists():
            try:
                WATCH_DIR.mkdir(parents=True, exist_ok=True)
                log.info("Created watch directory: %s", WATCH_DIR)
            except Exception as exc:
                log.warning("Cannot create watch dir %s: %s", WATCH_DIR, exc)
                return

        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="folder-watcher")
        self._thread.start()
        log.info("Folder watcher started: %s", WATCH_DIR)

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {
            "running": self._thread is not None and self._thread.is_alive(),
            "watch_dir": str(WATCH_DIR),
            "last_scan": self._last_scan,
            "total_processed": self._total_processed,
            "seen_count": len(self._seen),
        }

    # ── Main loop ──────────────────────────────────────────────────────────

    def _loop(self) -> None:
        while not self._stop.wait(timeout=POLL_SECONDS):
            self._scan()

    def _scan(self) -> None:
        try:
            if not WATCH_DIR.exists():
                return

            new_files: list[Path] = []
            for f in WATCH_DIR.iterdir():
                if f.is_file() and not f.name.startswith("."):
                    key = self._file_key(f)
                    if key not in self._seen:
                        new_files.append(f)

            for f in new_files:
                key = self._file_key(f)
                self._seen.add(key)
                self._total_processed += 1
                # Archive first so the watcher isn't blocked and the file disappears promptly
                archived = self._archive_file(f)
                process_path = archived if archived else f
                # Process in a background thread so large files (PSTs) don't block scanning
                t = threading.Thread(
                    target=self._process_safe,
                    args=(process_path,),
                    daemon=True,
                    name=f"watcher-{f.name[:20]}",
                )
                t.start()

            if new_files:
                self._save_seen()

            self._last_scan = datetime.now(UTC).isoformat()
        except Exception as exc:
            log.error("Folder scan error: %s", exc)

    # ── File routing ───────────────────────────────────────────────────────

    def _process_safe(self, path: Path) -> None:
        try:
            self._process(path)
        except Exception as exc:
            log.exception("Error processing %s: %s", path.name, exc)

    def _process(self, path: Path) -> None:
        ext = path.suffix.lower()
        log.info("Processing file: %s (type: %s)", path.name, ext)

        if ext in PST_EXTS:
            self._handle_pst(path)
        elif ext in EML_EXTS:
            self._handle_eml(path)
        elif ext in CALENDAR_EXTS:
            self._handle_ics(path)
        elif ext in AUDIO_EXTS:
            self._handle_audio(path)
        elif ext in SPREADSHEET_EXTS:
            self._handle_spreadsheet(path)
        elif ext in TEXT_EXTS:
            self._handle_text(path)
        else:
            log.info("Skipping unsupported file type: %s", path.name)

    def _handle_text(self, path: Path) -> None:
        from chaos_capture.watcher.file_handlers import handle_text
        text = handle_text(path)
        if text:
            self._db.create_capture(text, source_type="file_drop")
            log.info("Created capture from text file: %s", path.name)

    def _handle_eml(self, path: Path) -> None:
        from chaos_capture.watcher.file_handlers import handle_eml, extract_ics_from_eml
        from chaos_capture.calendar.ics_processor import parse_ics

        # Check for ICS attachments first
        ics_parts = extract_ics_from_eml(path)
        if ics_parts:
            for ics_bytes in ics_parts:
                self._push_ics_events(ics_bytes, path.name)

        # Also create inbox capture from the email content
        text = handle_eml(path)
        if text:
            self._db.create_capture(text, source_type="email_file")
            log.info("Created capture from .eml: %s", path.name)

    def _handle_ics(self, path: Path) -> None:
        ics_bytes = path.read_bytes()
        self._push_ics_events(ics_bytes, path.name)

    def _handle_audio(self, path: Path) -> None:
        from chaos_capture.watcher.file_handlers import handle_audio
        if not self._whisper:
            log.warning("Whisper not available — cannot transcribe %s", path.name)
            self._db.create_capture(
                f"[Audio file: {path.name} — transcription unavailable]",
                source_type="audio_file",
            )
            return
        text = handle_audio(path, self._whisper)
        if text:
            self._db.create_capture(text, source_type="audio_file")
            log.info("Created capture from audio: %s", path.name)

    def _handle_spreadsheet(self, path: Path) -> None:
        from chaos_capture.watcher.file_handlers import handle_spreadsheet
        items = handle_spreadsheet(path)
        count = 0
        for item in items:
            self._db.create_capture(item, source_type="spreadsheet")
            count += 1
        log.info("Created %d captures from spreadsheet: %s", count, path.name)

    def _handle_pst(self, path: Path) -> None:
        from chaos_capture.watcher.file_handlers import handle_pst
        emails, ics_list = handle_pst(path)

        # Emails → inbox of doom
        for text in emails:
            self._db.create_capture(text, source_type="pst_email")
        if emails:
            log.info("Created %d captures from PST emails: %s", len(emails), path.name)

        # Calendar items → local DB
        for ics_bytes in ics_list:
            self._push_ics_events(ics_bytes, path.name)
        if ics_list:
            log.info("Processed %d calendar items from PST: %s", len(ics_list), path.name)

    # ── Calendar event helper ──────────────────────────────────────────────

    def _push_ics_events(self, ics_bytes: bytes, source_name: str) -> None:
        from chaos_capture.calendar.ics_processor import parse_ics
        try:
            events = parse_ics(ics_bytes)
            for ev in events:
                self._db.upsert_work_calendar_event(ev)
            if events:
                log.info("Stored %d calendar events from %s", len(events), source_name)
        except Exception as exc:
            log.warning("ICS parse error from %s: %s", source_name, exc)

    # ── File archiving ─────────────────────────────────────────────────────

    def _archive_file(self, path: Path) -> Path | None:
        """Move file to 'processed' subfolder. Returns the new path, or None on failure."""
        processed_dir = WATCH_DIR / "processed"
        processed_dir.mkdir(exist_ok=True)
        dest = processed_dir / path.name
        if dest.exists():
            stem = path.stem
            ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            dest = processed_dir / f"{stem}_{ts}{path.suffix}"
        try:
            path.rename(dest)
            log.info("Archived %s → processed/%s", path.name, dest.name)
            return dest
        except Exception as exc:
            log.warning("Could not archive %s: %s", path.name, exc)
            return None
