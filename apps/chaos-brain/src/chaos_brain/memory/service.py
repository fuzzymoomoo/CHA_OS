from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass, asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from chaos_brain.settings import Settings


WING_NAME = "chaos-os"
ROOM_CONFIG = [
    (
        "captures",
        "Raw captures, inbox material, transcripts, and source fragments collected by CHA_OS.",
        ["capture", "inbox", "transcript", "source"],
    ),
    (
        "tasks",
        "Actionable tasks, due hints, and task-linked source excerpts.",
        ["task", "action", "todo", "due"],
    ),
    (
        "notes",
        "Freeform notes, distilled thoughts, and durable reference material.",
        ["note", "reference", "idea", "summary"],
    ),
    (
        "meetings",
        "Meeting summaries, commitments, and conversation-derived follow-ups.",
        ["meeting", "call", "transcript", "follow-up"],
    ),
    (
        "reviews",
        "Daily reviews, next-action outputs, and reflective operating notes.",
        ["review", "reflection", "next action", "daily"],
    ),
    (
        "shopping",
        "Shopping reminders and errands with provenance back to captures.",
        ["shopping", "buy", "errand", "store"],
    ),
]


@dataclass(slots=True)
class MemoryHit:
    room: str
    source: str
    score: float | None
    excerpt: str


@dataclass(slots=True)
class MemoryHealth:
    ok: bool
    enabled: bool
    cli_available: bool
    indexed: bool
    palace_path: str
    last_indexed_at: str | None = None
    warning: str | None = None


class MemoryService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def health(self) -> MemoryHealth:
        if not self.settings.mempalace_enabled:
            return MemoryHealth(
                ok=False,
                enabled=False,
                cli_available=False,
                indexed=False,
                palace_path=str(self.settings.mempalace_palace_dir),
                warning="MemPalace is disabled by configuration.",
            )

        cli_available = self._cli_available()
        state = self._load_state()
        indexed = self.settings.mempalace_palace_dir.exists()
        warning = None if cli_available else "MemPalace CLI is not available."

        return MemoryHealth(
            ok=cli_available,
            enabled=True,
            cli_available=cli_available,
            indexed=indexed,
            palace_path=str(self.settings.mempalace_palace_dir),
            last_indexed_at=state.get("lastIndexedAt"),
            warning=warning,
        )

    def wake_up(self, topic: str | None = None, seeds: list[str] | None = None, limit: int = 5) -> list[MemoryHit]:
        query_parts = [topic or "daily wake up"]
        query_parts.extend((seed or "").strip() for seed in (seeds or []) if (seed or "").strip())
        query = " ".join(query_parts[:6]).strip()
        return self.related(query=query, limit=limit)

    def related(self, query: str, room: str | None = None, limit: int = 5) -> list[MemoryHit]:
        health = self.health()
        if not health.enabled or not health.cli_available:
            return []

        self.ensure_index()

        args = ["search", query, "--wing", WING_NAME, "--results", str(limit)]
        if room:
            args.extend(["--room", room])
        result = self._run_mempalace(args, check=False)
        return self._parse_search_output(result.stdout)

    def ensure_index(self) -> None:
        if not self.settings.mempalace_enabled or not self._cli_available():
            return

        signature = self._source_signature()
        state = self._load_state()
        if (
            state.get("signature") == signature
            and self.settings.mempalace_palace_dir.exists()
            and self.settings.mempalace_materialized_dir.exists()
        ):
            return

        self._materialize()
        if self.settings.mempalace_palace_dir.exists():
            shutil.rmtree(self.settings.mempalace_palace_dir)
        self.settings.mempalace_palace_dir.parent.mkdir(parents=True, exist_ok=True)
        self._run_mempalace(
            [
                "mine",
                str(self.settings.mempalace_materialized_dir),
                "--wing",
                WING_NAME,
                "--agent",
                "chaos-os",
            ]
        )
        self._save_state(
            {
                "signature": signature,
                "lastIndexedAt": datetime.now(UTC).isoformat(),
            }
        )

    def write_review_artifact(self, kind: str, title: str, body: str) -> Path:
        self.settings.review_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        safe_kind = re.sub(r"[^a-z0-9-]+", "-", kind.lower()).strip("-") or "review"
        path = self.settings.review_dir / f"{stamp}-{safe_kind}.md"
        content = f"# {title}\n\n{body.strip()}\n"
        path.write_text(content, encoding="utf-8")
        return path

    def format_hits(self, hits: list[MemoryHit]) -> str:
        if not hits:
            return "(none)"
        lines: list[str] = []
        for hit in hits:
            header = f"- [{hit.room}] {hit.source}"
            if hit.score is not None:
                header += f" (score {hit.score:.3f})"
            lines.append(header)
            lines.append(f"  {hit.excerpt}")
        return "\n".join(lines)

    def _cli_available(self) -> bool:
        try:
            self._run_mempalace(["status"], check=False)
            return True
        except Exception:
            return False

    def _run_mempalace(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        cmd = [self.settings.mempalace_cmd, "--palace", str(self.settings.mempalace_palace_dir), *args]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
        )
        if check and result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "MemPalace command failed")
        return result

    def _load_state(self) -> dict[str, Any]:
        if not self.settings.mempalace_state_path.exists():
            return {}
        try:
            return json.loads(self.settings.mempalace_state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self, data: dict[str, Any]) -> None:
        self.settings.mempalace_state_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings.mempalace_state_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _source_signature(self) -> str:
        parts: list[str] = []
        parts.append(f"db:{self._mtime(self.settings.chaos_db_path)}")
        parts.append(f"reviews:{self._dir_signature(self.settings.review_dir)}")
        return "|".join(parts)

    def _dir_signature(self, path: Path) -> str:
        if not path.exists():
            return "missing"
        values = [f"{p.name}:{self._mtime(p)}" for p in sorted(path.glob("*.md"))]
        return ",".join(values) if values else "empty"

    def _mtime(self, path: Path) -> int:
        return int(path.stat().st_mtime) if path.exists() else 0

    def _materialize(self) -> None:
        root = self.settings.mempalace_materialized_dir
        if root.exists():
            shutil.rmtree(root)
        for room, _, _ in ROOM_CONFIG:
            (root / room).mkdir(parents=True, exist_ok=True)
        self._write_project_config(root)

        if not self.settings.chaos_db_path.exists():
            return

        with sqlite3.connect(self.settings.chaos_db_path) as conn:
            conn.row_factory = sqlite3.Row
            captures = conn.execute("select * from capture_items order by created_at desc").fetchall()
            tasks = conn.execute("select * from tasks order by created_at desc").fetchall()
            notes = conn.execute("select * from notes order by created_at desc").fetchall()
            shopping = conn.execute("select * from shopping_items order by created_at desc").fetchall()

            capture_map = {row["id"]: row for row in captures}

            for row in captures:
                body = [
                    f"# Capture: {row['id']}",
                    "",
                    f"- Created: {row['created_at']}",
                    f"- Source: {row['source_type']}",
                    f"- Status: {row['status']}",
                    f"- Classification: {row['ai_type'] or 'unknown'}",
                    f"- Summary: {row['ai_summary'] or '(none)'}",
                    "",
                    "## Transcript",
                    "",
                    row["transcript"] or row["raw_content"] or "",
                ]
                (root / "captures" / f"capture-{row['id']}.md").write_text("\n".join(body), encoding="utf-8")

            for row in tasks:
                capture = capture_map.get(row["source_capture_id"])
                capture_excerpt = ""
                if capture is not None:
                    capture_excerpt = (capture["ai_summary"] or capture["transcript"] or capture["raw_content"] or "")[:500]
                body = [
                    f"# Task: {row['title']}",
                    "",
                    f"- Task ID: {row['id']}",
                    f"- Created: {row['created_at']}",
                    f"- Status: {row['status']}",
                    f"- Due hint: {row['due_hint'] or '(none)'}",
                    f"- Source capture: {row['source_capture_id'] or '(none)'}",
                    "",
                    "## Notes",
                    "",
                    row["notes"] or "(none)",
                    "",
                    "## Source excerpt",
                    "",
                    capture_excerpt or "(none)",
                ]
                (root / "tasks" / f"task-{row['id']}.md").write_text("\n".join(body), encoding="utf-8")

            for row in notes:
                room = "meetings" if (row["title"] or "").startswith("Meeting:") else "notes"
                body = [
                    f"# Note: {row['title']}",
                    "",
                    f"- Note ID: {row['id']}",
                    f"- Created: {row['created_at']}",
                    f"- Source capture: {row['source_capture_id'] or '(none)'}",
                    "",
                    row["content"] or "",
                ]
                (root / room / f"note-{row['id']}.md").write_text("\n".join(body), encoding="utf-8")

            for row in shopping:
                body = [
                    f"# Shopping item: {row['name']}",
                    "",
                    f"- Item ID: {row['id']}",
                    f"- Created: {row['created_at']}",
                    f"- Quantity: {row['quantity'] or '(none)'}",
                    f"- Store: {row['store'] or '(none)'}",
                    f"- Checked: {'yes' if row['checked'] else 'no'}",
                    f"- Source capture: {row['source_capture_id'] or '(none)'}",
                ]
                (root / "shopping" / f"shopping-{row['id']}.md").write_text("\n".join(body), encoding="utf-8")

        if self.settings.review_dir.exists():
            for path in sorted(self.settings.review_dir.glob("*.md")):
                shutil.copy2(path, root / "reviews" / path.name)

    def _write_project_config(self, root: Path) -> None:
        lines = [f"wing: {WING_NAME}", "rooms:"]
        for room, description, keywords in ROOM_CONFIG:
            lines.extend(
                [
                    f"  - name: {room}",
                    f"    description: {description}",
                    "    keywords:",
                ]
            )
            for keyword in keywords:
                lines.append(f"      - {keyword}")
        lines.append("")
        (root / "mempalace.yaml").write_text("\n".join(lines), encoding="utf-8")

    def _parse_search_output(self, output: str) -> list[MemoryHit]:
        hits: list[MemoryHit] = []
        current: dict[str, Any] | None = None
        excerpt_lines: list[str] = []

        def flush() -> None:
            nonlocal current, excerpt_lines
            if current is None:
                return
            hits.append(
                MemoryHit(
                    room=current.get("room", "general"),
                    source=current.get("source", "unknown"),
                    score=current.get("score"),
                    excerpt=" ".join(line.strip() for line in excerpt_lines).strip(),
                )
            )
            current = None
            excerpt_lines = []

        for raw_line in output.splitlines():
            line = raw_line.rstrip()
            match = re.match(r"^\s*\[\d+\]\s+[^/]+/\s*(.+)$", line)
            if match:
                flush()
                current = {"room": match.group(1).strip()}
                continue
            if current is None:
                continue
            stripped = line.strip()
            if stripped.startswith("Source:"):
                current["source"] = stripped.removeprefix("Source:").strip()
                continue
            if stripped.startswith("Match:"):
                try:
                    current["score"] = float(stripped.removeprefix("Match:").strip())
                except ValueError:
                    current["score"] = None
                continue
            if stripped and not stripped.startswith("=") and not stripped.startswith("-" * 3):
                excerpt_lines.append(stripped)
        flush()
        return [hit for hit in hits if hit.excerpt]
