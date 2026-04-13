from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterator
from uuid import uuid4

from chaos_capture.domain.capture_item import CaptureItem, NoteItem, ShoppingItem, TaskDuplicateCandidate, TaskItem


TASK_STOPWORDS = {
    "a",
    "an",
    "and",
    "for",
    "from",
    "in",
    "my",
    "of",
    "on",
    "the",
    "to",
    "with",
}

ACTION_ALIASES = {
    "arrange": "schedule",
    "book": "schedule",
    "call": "schedule",
    "make": "schedule",
    "phone": "schedule",
    "schedule": "schedule",
    "cancel": "cancel",
    "check": "check",
    "complete": "complete",
    "confirm": "check",
    "file": "submit",
    "finish": "complete",
    "get": "start",
    "install": "install",
    "pay": "pay",
    "renew": "renew",
    "review": "check",
    "validate": "check",
    "verify": "check",
    "buy": "buy",
    "order": "buy",
    "purchase": "buy",
    "email": "send",
    "message": "send",
    "reply": "send",
    "send": "send",
    "fix": "fix",
    "repair": "fix",
    "resolve": "fix",
    "settle": "pay",
    "start": "start",
    "submit": "submit",
    "update": "update",
}

TOKEN_ALIASES = {
    "appt": "appointment",
    "certs": "certificate",
    "dentists": "dentist",
    "ios": "ios",
}

CONTEXT_STOPWORDS = TASK_STOPWORDS | {
    "capture",
    "context",
    "duplicate",
    "merged",
    "note",
    "notes",
    "reminder",
    "source",
    "summary",
    "task",
    "tasks",
}

SHOPPING_STOPWORDS = {
    "a",
    "an",
    "buy",
    "for",
    "get",
    "grab",
    "more",
    "need",
    "order",
    "pick",
    "pickup",
    "purchase",
    "some",
    "the",
}


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                create table if not exists capture_items (
                    id text primary key,
                    created_at text not null,
                    source_type text not null,
                    raw_content text not null,
                    transcript text not null,
                    status text not null,
                    ai_type text null,
                    ai_confidence real null,
                    ai_summary text null,
                    tags_json text not null,
                    linked_project_id text null
                );

                create table if not exists tasks (
                    id text primary key,
                    created_at text not null,
                    title text not null,
                    notes text null,
                    status text not null,
                    source_capture_id text null,
                    due_hint text null,
                    priority text null
                );

                create table if not exists task_sources (
                    task_id text not null,
                    capture_id text not null,
                    created_at text not null,
                    unique(task_id, capture_id)
                );

                create index if not exists idx_task_sources_task_id on task_sources (task_id);

                create table if not exists shopping_items (
                    id text primary key,
                    created_at text not null,
                    name text not null,
                    quantity text null,
                    store text null,
                    notes text null,
                    checked integer not null,
                    source_capture_id text null
                );

                create table if not exists shopping_sources (
                    shopping_item_id text not null,
                    capture_id text not null,
                    created_at text not null,
                    unique(shopping_item_id, capture_id)
                );

                create index if not exists idx_shopping_sources_item_id on shopping_sources (shopping_item_id);

                create table if not exists notes (
                    id text primary key,
                    created_at text not null,
                    title text not null,
                    content text not null,
                    source_capture_id text null
                );

                create table if not exists work_calendar_events (
                    id text primary key,
                    title text not null,
                    start_dt text not null,
                    end_dt text not null,
                    location text,
                    description text,
                    organizer text,
                    status text not null default 'CONFIRMED',
                    all_day integer not null default 0,
                    updated_at text not null
                );
                """
            )
            self._migrate_task_sources(conn)
            self._migrate_shopping_schema(conn)

    @staticmethod
    def now() -> str:
        return datetime.now(UTC).isoformat()

    def create_capture(self, text: str, source_type: str = "text") -> CaptureItem:
        item = CaptureItem(
            id=str(uuid4()),
            createdAt=self.now(),
            sourceType=source_type,
            rawContent=text,
            transcript=text,
            status="new",
            tags=[],
            linkedProjectId=None,
        )
        with self.connect() as conn:
            conn.execute(
                """
                insert into capture_items (
                    id, created_at, source_type, raw_content, transcript, status,
                    ai_type, ai_confidence, ai_summary, tags_json, linked_project_id
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.createdAt,
                    item.sourceType,
                    item.rawContent,
                    item.transcript,
                    item.status,
                    item.aiType,
                    item.aiConfidence,
                    item.aiSummary,
                    json.dumps(item.tags),
                    item.linkedProjectId,
                ),
            )
        return item

    def list_captures(self, limit: int = 50, include_archived: bool = False) -> list[CaptureItem]:
        with self.connect() as conn:
            if include_archived:
                rows = conn.execute(
                    "select * from capture_items order by created_at desc limit ?",
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "select * from capture_items where status != 'archived' order by created_at desc limit ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_capture(row) for row in rows]

    def get_capture(self, capture_id: str) -> CaptureItem | None:
        with self.connect() as conn:
            row = conn.execute(
                "select * from capture_items where id = ?",
                (capture_id,),
            ).fetchone()
        return self._row_to_capture(row) if row else None

    def update_capture_classification(self, capture_id: str, *, ai_type: str, ai_confidence: float, ai_summary: str, status: str) -> CaptureItem | None:
        with self.connect() as conn:
            conn.execute(
                """
                update capture_items
                set ai_type = ?, ai_confidence = ?, ai_summary = ?, status = ?
                where id = ?
                """,
                (ai_type, ai_confidence, ai_summary, status, capture_id),
            )
        return self.get_capture(capture_id)

    def update_capture_raw(self, capture_id: str, raw_content: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "update capture_items set raw_content = ?, transcript = ? where id = ?",
                (raw_content, raw_content, capture_id),
            )

    def create_task(self, *, title: str, notes: str | None = None, source_capture_id: str | None = None, due_hint: str | None = None) -> TaskItem:
        clean_title = title.strip()
        clean_notes = notes.strip() if notes and notes.strip() else None
        clean_due_hint = due_hint.strip() if due_hint and due_hint.strip() else None
        clean_source_capture_id = source_capture_id.strip() if source_capture_id and source_capture_id.strip() else None

        with self.connect() as conn:
            duplicate = self._find_duplicate_task(
                conn,
                clean_title,
                notes=clean_notes,
                due_hint=clean_due_hint,
            )
            if duplicate is not None:
                merged = self._merge_task_duplicate(
                    conn,
                    duplicate,
                    notes=clean_notes,
                    source_capture_id=clean_source_capture_id,
                    due_hint=clean_due_hint,
                )
                return self._row_to_task(conn, merged)

            item = TaskItem(
                id=str(uuid4()),
                createdAt=self.now(),
                title=clean_title,
                notes=clean_notes,
                status="todo",
                sourceCaptureId=clean_source_capture_id,
                sourceCaptureIds=[clean_source_capture_id] if clean_source_capture_id else [],
                dueHint=clean_due_hint,
                priority=None,
            )
            conn.execute(
                "insert into tasks (id, created_at, title, notes, status, source_capture_id, due_hint, priority) values (?, ?, ?, ?, ?, ?, ?, ?)",
                (item.id, item.createdAt, item.title, item.notes, item.status, item.sourceCaptureId, item.dueHint, item.priority),
            )
            if clean_source_capture_id:
                self._ensure_task_source(conn, item.id, clean_source_capture_id, created_at=item.createdAt)
        return item

    def list_tasks(self) -> list[TaskItem]:
        with self.connect() as conn:
            rows = conn.execute("select * from tasks order by created_at desc").fetchall()
            source_map = self._load_task_sources(conn, [row["id"] for row in rows])
            return [self._row_to_task(conn, row, source_map.get(row["id"], [])) for row in rows]

    def get_task(self, task_id: str) -> TaskItem | None:
        with self.connect() as conn:
            row = conn.execute("select * from tasks where id = ?", (task_id,)).fetchone()
            if row is None:
                return None
            return self._row_to_task(conn, row)

    def find_task_duplicate_candidates(self, task_id: str, *, limit: int = 8, soft: bool = False) -> list[TaskDuplicateCandidate]:
        with self.connect() as conn:
            focus = conn.execute("select * from tasks where id = ?", (task_id,)).fetchone()
            if focus is None:
                return []

            rows = conn.execute(
                "select * from tasks where id != ? and status != 'done' order by created_at desc limit 150",
                (task_id,),
            ).fetchall()
            source_map = self._load_task_sources(conn, [focus["id"], *[row["id"] for row in rows]])

            candidates: list[tuple[sqlite3.Row, float, str]] = []
            threshold = 0.56 if soft else 0.78
            for row in rows:
                metrics = _task_similarity_metrics(
                    focus["title"],
                    row["title"],
                    existing_notes=focus["notes"],
                    new_notes=row["notes"],
                    existing_due_hint=focus["due_hint"],
                    new_due_hint=row["due_hint"],
                )
                score = _task_soft_candidate_score_from_metrics(metrics) if soft else _task_duplicate_score_from_metrics(metrics)
                if score < threshold:
                    continue
                candidates.append((row, score, _task_candidate_reason(metrics)))

            candidates.sort(key=lambda item: item[1], reverse=True)
            return [
                TaskDuplicateCandidate(
                    task=self._row_to_task(conn, row, source_map.get(row["id"], [])),
                    score=round(score, 2),
                    reason=reason,
                )
                for row, score, reason in candidates[:limit]
            ]

    def consolidate_tasks(self, target_task_id: str, merged_task_ids: list[str]) -> TaskItem | None:
        merge_ids = [task_id for task_id in dict.fromkeys(merged_task_ids) if task_id and task_id != target_task_id]
        if not merge_ids:
            return self.get_task(target_task_id)

        with self.connect() as conn:
            target = conn.execute("select * from tasks where id = ?", (target_task_id,)).fetchone()
            if target is None:
                return None

            rows = conn.execute(
                f"select * from tasks where id in ({','.join('?' for _ in merge_ids)})",
                merge_ids,
            ).fetchall()
            if not rows:
                return self._row_to_task(conn, target)

            merged_notes = target["notes"]
            merged_due_hint = target["due_hint"]
            merged_source_capture_id = target["source_capture_id"]

            for row in rows:
                merged_notes = _merge_task_notes(merged_notes, row["notes"])
                if not merged_due_hint and row["due_hint"]:
                    merged_due_hint = row["due_hint"]
                if not merged_source_capture_id and row["source_capture_id"]:
                    merged_source_capture_id = row["source_capture_id"]

                for capture_id in self._task_source_ids(conn, row["id"]):
                    self._ensure_task_source(conn, target_task_id, capture_id, created_at=row["created_at"])

            conn.execute(
                """
                update tasks
                set notes = ?, due_hint = ?, source_capture_id = ?
                where id = ?
                """,
                (merged_notes, merged_due_hint, merged_source_capture_id, target_task_id),
            )
            conn.execute(
                f"delete from task_sources where task_id in ({','.join('?' for _ in merge_ids)})",
                merge_ids,
            )
            conn.execute(
                f"delete from tasks where id in ({','.join('?' for _ in merge_ids)})",
                merge_ids,
            )
            refreshed = conn.execute("select * from tasks where id = ?", (target_task_id,)).fetchone()
            return self._row_to_task(conn, refreshed) if refreshed else None

    def create_shopping_item(
        self,
        *,
        name: str,
        quantity: str | None = None,
        store: str | None = None,
        notes: str | None = None,
        source_capture_id: str | None = None,
    ) -> ShoppingItem:
        clean_name = name.strip()
        clean_quantity = quantity.strip() if quantity and quantity.strip() else None
        clean_store = store.strip() if store and store.strip() else None
        clean_notes = notes.strip() if notes and notes.strip() else None
        clean_source_capture_id = source_capture_id.strip() if source_capture_id and source_capture_id.strip() else None

        with self.connect() as conn:
            duplicate = self._find_duplicate_shopping_item(conn, clean_name)
            if duplicate is not None:
                merged = self._merge_shopping_duplicate(
                    conn,
                    duplicate,
                    quantity=clean_quantity,
                    store=clean_store,
                    notes=clean_notes,
                    source_capture_id=clean_source_capture_id,
                )
                return self._row_to_shopping(conn, merged)

            item = ShoppingItem(
                id=str(uuid4()),
                createdAt=self.now(),
                name=clean_name,
                quantity=clean_quantity,
                store=clean_store,
                notes=clean_notes,
                checked=False,
                sourceCaptureId=clean_source_capture_id,
                sourceCaptureIds=[clean_source_capture_id] if clean_source_capture_id else [],
            )
            conn.execute(
                """
                insert into shopping_items (id, created_at, name, quantity, store, notes, checked, source_capture_id)
                values (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.createdAt,
                    item.name,
                    item.quantity,
                    item.store,
                    item.notes,
                    int(item.checked),
                    item.sourceCaptureId,
                ),
            )
            if clean_source_capture_id:
                self._ensure_shopping_source(conn, item.id, clean_source_capture_id, created_at=item.createdAt)
        return item

    def list_shopping_items(self) -> list[ShoppingItem]:
        with self.connect() as conn:
            rows = conn.execute("select * from shopping_items order by created_at desc").fetchall()
            source_map = self._load_shopping_sources(conn, [row["id"] for row in rows])
            return [self._row_to_shopping(conn, row, source_map.get(row["id"], [])) for row in rows]

    def get_shopping_item(self, item_id: str) -> ShoppingItem | None:
        with self.connect() as conn:
            row = conn.execute("select * from shopping_items where id = ?", (item_id,)).fetchone()
            if row is None:
                return None
            return self._row_to_shopping(conn, row)

    def create_note(self, *, title: str, content: str, source_capture_id: str | None = None) -> NoteItem:
        item = NoteItem(
            id=str(uuid4()),
            createdAt=self.now(),
            title=title,
            content=content,
            sourceCaptureId=source_capture_id,
        )
        with self.connect() as conn:
            conn.execute(
                "insert into notes (id, created_at, title, content, source_capture_id) values (?, ?, ?, ?, ?)",
                (item.id, item.createdAt, item.title, item.content, item.sourceCaptureId),
            )
        return item

    def list_notes(self) -> list[NoteItem]:
        with self.connect() as conn:
            rows = conn.execute("select * from notes order by created_at desc").fetchall()
        return [
            NoteItem(
                id=row["id"],
                createdAt=row["created_at"],
                title=row["title"],
                content=row["content"],
                sourceCaptureId=row["source_capture_id"],
            )
            for row in rows
        ]

    def get_note(self, note_id: str) -> NoteItem | None:
        with self.connect() as conn:
            row = conn.execute("select * from notes where id = ?", (note_id,)).fetchone()
        if row is None:
            return None
        return NoteItem(
            id=row["id"],
            createdAt=row["created_at"],
            title=row["title"],
            content=row["content"],
            sourceCaptureId=row["source_capture_id"],
        )

    def archive_capture(self, capture_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("update capture_items set status = 'archived' where id = ?", (capture_id,))
            return cur.rowcount > 0

    def delete_capture(self, capture_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("delete from capture_items where id = ?", (capture_id,))
            return cur.rowcount > 0

    def complete_task(self, task_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("update tasks set status = 'done' where id = ?", (task_id,))
            return cur.rowcount > 0

    def delete_task(self, task_id: str) -> bool:
        with self.connect() as conn:
            conn.execute("delete from task_sources where task_id = ?", (task_id,))
            cur = conn.execute("delete from tasks where id = ?", (task_id,))
            return cur.rowcount > 0

    def toggle_shopping_item(self, item_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("update shopping_items set checked = 1 - checked where id = ?", (item_id,))
            return cur.rowcount > 0

    def delete_shopping_item(self, item_id: str) -> bool:
        with self.connect() as conn:
            conn.execute("delete from shopping_sources where shopping_item_id = ?", (item_id,))
            cur = conn.execute("delete from shopping_items where id = ?", (item_id,))
            return cur.rowcount > 0

    # ── Work calendar ─────────────────────────────────────────────────────────

    def upsert_work_calendar_event(self, event: "IcsEvent") -> None:  # type: ignore[name-defined]
        """Insert or replace a work calendar event. Deletes if event.cancelled."""
        with self.connect() as conn:
            if event.cancelled:
                conn.execute("delete from work_calendar_events where id = ?", (event.uid,))
            else:
                conn.execute(
                    """
                    insert or replace into work_calendar_events
                      (id, title, start_dt, end_dt, location, description, organizer, status, all_day, updated_at)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.uid, event.title,
                        event.start.isoformat(), event.end.isoformat(),
                        event.location, event.description, event.organizer,
                        event.status, int(event.all_day), self.now(),
                    ),
                )

    def get_work_calendar_events(self, start: "datetime", end: "datetime") -> list[dict]:  # type: ignore[name-defined]
        """Return events whose start falls within [start, end)."""
        with self.connect() as conn:
            rows = conn.execute(
                "select * from work_calendar_events where start_dt >= ? and start_dt < ? order by start_dt",
                (start.isoformat(), end.isoformat()),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_note(self, note_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("delete from notes where id = ?", (note_id,))
            return cur.rowcount > 0

    def get_dashboard(self) -> dict[str, int | str | None]:
        captures = self.list_captures(limit=1)
        with self.connect() as conn:
            inbox_count = conn.execute("select count(*) from capture_items where status != 'archived'").fetchone()[0]
            task_count = conn.execute("select count(*) from tasks where status = 'todo'").fetchone()[0]
            shopping_count = conn.execute("select count(*) from shopping_items where checked = 0").fetchone()[0]
        return {
            "inboxCount": inbox_count,
            "taskCount": task_count,
            "shoppingCount": shopping_count,
            "recentCapturePreview": captures[0].transcript if captures else None,
        }

    @staticmethod
    def _row_to_capture(row: sqlite3.Row) -> CaptureItem:
        return CaptureItem(
            id=row["id"],
            createdAt=row["created_at"],
            sourceType=row["source_type"],
            rawContent=row["raw_content"],
            transcript=row["transcript"],
            status=row["status"],
            aiType=row["ai_type"],
            aiConfidence=row["ai_confidence"],
            aiSummary=row["ai_summary"],
            tags=json.loads(row["tags_json"]),
            linkedProjectId=row["linked_project_id"],
        )

    @staticmethod
    def _migrate_task_sources(conn: sqlite3.Connection) -> None:
        rows = conn.execute(
            "select id, source_capture_id, created_at from tasks where source_capture_id is not null and trim(source_capture_id) != ''"
        ).fetchall()
        conn.executemany(
            "insert or ignore into task_sources (task_id, capture_id, created_at) values (?, ?, ?)",
            [(row["id"], row["source_capture_id"], row["created_at"]) for row in rows],
        )

    @staticmethod
    def _migrate_shopping_schema(conn: sqlite3.Connection) -> None:
        columns = {
            row["name"]
            for row in conn.execute("pragma table_info(shopping_items)").fetchall()
        }
        if "notes" not in columns:
            conn.execute("alter table shopping_items add column notes text null")

        rows = conn.execute(
            """
            select id, source_capture_id, created_at
            from shopping_items
            where source_capture_id is not null and trim(source_capture_id) != ''
            """
        ).fetchall()
        conn.executemany(
            """
            insert or ignore into shopping_sources (shopping_item_id, capture_id, created_at)
            values (?, ?, ?)
            """,
            [(row["id"], row["source_capture_id"], row["created_at"]) for row in rows],
        )

    def _row_to_task(self, conn: sqlite3.Connection, row: sqlite3.Row, source_capture_ids: list[str] | None = None) -> TaskItem:
        sources = source_capture_ids if source_capture_ids is not None else self._task_source_ids(conn, row["id"])
        primary_source = row["source_capture_id"] or (sources[0] if sources else None)
        return TaskItem(
            id=row["id"],
            createdAt=row["created_at"],
            title=row["title"],
            notes=row["notes"],
            status=row["status"],
            sourceCaptureId=primary_source,
            sourceCaptureIds=sources,
            dueHint=row["due_hint"],
            priority=row["priority"],
        )

    def _row_to_shopping(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        source_capture_ids: list[str] | None = None,
    ) -> ShoppingItem:
        sources = source_capture_ids if source_capture_ids is not None else self._shopping_source_ids(conn, row["id"])
        primary_source = row["source_capture_id"] or (sources[0] if sources else None)
        return ShoppingItem(
            id=row["id"],
            createdAt=row["created_at"],
            name=row["name"],
            quantity=row["quantity"],
            store=row["store"],
            notes=row["notes"],
            checked=bool(row["checked"]),
            sourceCaptureId=primary_source,
            sourceCaptureIds=sources,
        )

    @staticmethod
    def _load_task_sources(conn: sqlite3.Connection, task_ids: list[str]) -> dict[str, list[str]]:
        clean_ids = [task_id for task_id in task_ids if task_id]
        if not clean_ids:
            return {}
        rows = conn.execute(
            f"select task_id, capture_id from task_sources where task_id in ({','.join('?' for _ in clean_ids)}) order by created_at asc",
            clean_ids,
        ).fetchall()
        mapping: dict[str, list[str]] = {task_id: [] for task_id in clean_ids}
        for row in rows:
            mapping.setdefault(row["task_id"], []).append(row["capture_id"])
        return mapping

    def _task_source_ids(self, conn: sqlite3.Connection, task_id: str) -> list[str]:
        return self._load_task_sources(conn, [task_id]).get(task_id, [])

    @staticmethod
    def _ensure_task_source(conn: sqlite3.Connection, task_id: str, capture_id: str, *, created_at: str | None = None) -> None:
        clean_capture_id = capture_id.strip()
        if not clean_capture_id:
            return
        conn.execute(
            "insert or ignore into task_sources (task_id, capture_id, created_at) values (?, ?, ?)",
            (task_id, clean_capture_id, created_at or datetime.now(UTC).isoformat()),
        )

    @staticmethod
    def _load_shopping_sources(conn: sqlite3.Connection, item_ids: list[str]) -> dict[str, list[str]]:
        clean_ids = [item_id for item_id in item_ids if item_id]
        if not clean_ids:
            return {}
        rows = conn.execute(
            f"""
            select shopping_item_id, capture_id
            from shopping_sources
            where shopping_item_id in ({','.join('?' for _ in clean_ids)})
            order by created_at asc
            """,
            clean_ids,
        ).fetchall()
        mapping: dict[str, list[str]] = {item_id: [] for item_id in clean_ids}
        for row in rows:
            mapping.setdefault(row["shopping_item_id"], []).append(row["capture_id"])
        return mapping

    def _shopping_source_ids(self, conn: sqlite3.Connection, item_id: str) -> list[str]:
        return self._load_shopping_sources(conn, [item_id]).get(item_id, [])

    @staticmethod
    def _ensure_shopping_source(
        conn: sqlite3.Connection,
        shopping_item_id: str,
        capture_id: str,
        *,
        created_at: str | None = None,
    ) -> None:
        clean_capture_id = capture_id.strip()
        if not clean_capture_id:
            return
        conn.execute(
            """
            insert or ignore into shopping_sources (shopping_item_id, capture_id, created_at)
            values (?, ?, ?)
            """,
            (shopping_item_id, clean_capture_id, created_at or datetime.now(UTC).isoformat()),
        )

    def _find_duplicate_shopping_item(self, conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
        normalized_name = _shopping_key(name)
        if not normalized_name:
            return None
        rows = conn.execute(
            "select * from shopping_items where checked = 0 order by created_at desc limit 200"
        ).fetchall()
        for row in rows:
            if _shopping_key(row["name"]) == normalized_name:
                return row
        return None

    def _merge_shopping_duplicate(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        quantity: str | None,
        store: str | None,
        notes: str | None,
        source_capture_id: str | None,
    ) -> sqlite3.Row:
        merged_quantity = _merge_optional_detail(row["quantity"], quantity)
        merged_store = _merge_optional_detail(row["store"], store)
        merged_notes = _merge_shopping_notes(row["notes"], notes)
        merged_source_capture_id = row["source_capture_id"] or source_capture_id
        if source_capture_id:
            self._ensure_shopping_source(conn, row["id"], source_capture_id)

        if (
            merged_quantity == row["quantity"]
            and merged_store == row["store"]
            and merged_notes == row["notes"]
            and merged_source_capture_id == row["source_capture_id"]
        ):
            return row

        conn.execute(
            """
            update shopping_items
            set quantity = ?, store = ?, notes = ?, source_capture_id = ?
            where id = ?
            """,
            (merged_quantity, merged_store, merged_notes, merged_source_capture_id, row["id"]),
        )
        refreshed = conn.execute("select * from shopping_items where id = ?", (row["id"],)).fetchone()
        return refreshed or row

    def _find_duplicate_task(
        self,
        conn: sqlite3.Connection,
        title: str,
        *,
        notes: str | None,
        due_hint: str | None,
    ) -> sqlite3.Row | None:
        rows = conn.execute(
            "select * from tasks where status != 'done' order by created_at desc limit 100"
        ).fetchall()

        best_row: sqlite3.Row | None = None
        best_score = 0.0
        for row in rows:
            score = _task_duplicate_score(
                row["title"],
                title,
                existing_notes=row["notes"],
                new_notes=notes,
                existing_due_hint=row["due_hint"],
                new_due_hint=due_hint,
            )
            if score > best_score:
                best_score = score
                best_row = row

        return best_row if best_score >= 0.86 else None

    def _merge_task_duplicate(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        notes: str | None,
        source_capture_id: str | None,
        due_hint: str | None,
    ) -> sqlite3.Row:
        merged_notes = _merge_task_notes(row["notes"], notes)
        merged_due_hint = row["due_hint"] or due_hint
        merged_source_capture_id = row["source_capture_id"] or source_capture_id
        if source_capture_id:
            self._ensure_task_source(conn, row["id"], source_capture_id)

        if (
            merged_notes == row["notes"]
            and merged_due_hint == row["due_hint"]
            and merged_source_capture_id == row["source_capture_id"]
        ):
            return row

        conn.execute(
            """
            update tasks
            set notes = ?, due_hint = ?, source_capture_id = ?
            where id = ?
            """,
            (merged_notes, merged_due_hint, merged_source_capture_id, row["id"]),
        )
        refreshed = conn.execute("select * from tasks where id = ?", (row["id"],)).fetchone()
        return refreshed or row


def _task_duplicate_score(
    existing_title: str,
    new_title: str,
    *,
    existing_notes: str | None = None,
    new_notes: str | None = None,
    existing_due_hint: str | None = None,
    new_due_hint: str | None = None,
) -> float:
    return _task_duplicate_score_from_metrics(
        _task_similarity_metrics(
            existing_title,
            new_title,
            existing_notes=existing_notes,
            new_notes=new_notes,
            existing_due_hint=existing_due_hint,
            new_due_hint=new_due_hint,
        )
    )


def _task_similarity_metrics(
    existing_title: str,
    new_title: str,
    *,
    existing_notes: str | None = None,
    new_notes: str | None = None,
    existing_due_hint: str | None = None,
    new_due_hint: str | None = None,
) -> dict[str, float | int | bool | str | None]:
    existing_action, existing_focus, existing_normalized = _task_signature(existing_title)
    new_action, new_focus, new_normalized = _task_signature(new_title)

    if not existing_normalized or not new_normalized:
        return {
            "existing_action": existing_action,
            "new_action": new_action,
            "existing_normalized": existing_normalized,
            "new_normalized": new_normalized,
            "title_ratio": 0.0,
            "focus_overlap": 0.0,
            "shared_focus": 0,
            "action_compatible": False,
            "context_overlap": 0.0,
            "due_overlap": 0.0,
            "exact_match": False,
        }

    title_ratio = SequenceMatcher(None, existing_normalized, new_normalized).ratio()
    focus_overlap = _jaccard(existing_focus, new_focus)
    shared_focus = len(existing_focus & new_focus)
    action_compatible = (
        existing_action == new_action
        or existing_action is None
        or new_action is None
    )
    context_overlap = _context_overlap(existing_title, new_title, existing_notes, new_notes)
    due_overlap = _due_hint_overlap(existing_due_hint, new_due_hint)

    return {
        "existing_action": existing_action,
        "new_action": new_action,
        "existing_normalized": existing_normalized,
        "new_normalized": new_normalized,
        "title_ratio": title_ratio,
        "focus_overlap": focus_overlap,
        "shared_focus": shared_focus,
        "action_compatible": action_compatible,
        "context_overlap": context_overlap,
        "due_overlap": due_overlap,
        "exact_match": existing_normalized == new_normalized,
    }


def _task_duplicate_score_from_metrics(metrics: dict[str, float | int | bool | str | None]) -> float:
    if not metrics["existing_normalized"] or not metrics["new_normalized"]:
        return 0.0
    if metrics["exact_match"]:
        return 1.0

    title_ratio = float(metrics["title_ratio"])
    focus_overlap = float(metrics["focus_overlap"])
    shared_focus = int(metrics["shared_focus"])
    action_compatible = bool(metrics["action_compatible"])
    context_overlap = float(metrics["context_overlap"])
    due_overlap = float(metrics["due_overlap"])

    if action_compatible and shared_focus >= 2 and focus_overlap >= 0.8:
        return max(0.9, title_ratio)
    if action_compatible and shared_focus >= 2 and focus_overlap >= 0.6 and title_ratio >= 0.72:
        return 0.88
    if action_compatible and shared_focus >= 1 and focus_overlap >= 0.5 and context_overlap >= 0.78:
        return 0.9
    if action_compatible and shared_focus >= 1 and focus_overlap >= 0.5 and due_overlap >= 0.9 and title_ratio >= 0.55:
        return 0.88
    if action_compatible and shared_focus >= 1 and focus_overlap >= 0.5 and context_overlap >= 0.58 and title_ratio >= 0.55:
        return 0.87
    if action_compatible and title_ratio >= 0.93:
        return title_ratio
    return 0.0


def _task_soft_candidate_score(
    existing_title: str,
    new_title: str,
    *,
    existing_notes: str | None = None,
    new_notes: str | None = None,
    existing_due_hint: str | None = None,
    new_due_hint: str | None = None,
) -> float:
    return _task_soft_candidate_score_from_metrics(
        _task_similarity_metrics(
            existing_title,
            new_title,
            existing_notes=existing_notes,
            new_notes=new_notes,
            existing_due_hint=existing_due_hint,
            new_due_hint=new_due_hint,
        )
    )


def _task_soft_candidate_score_from_metrics(metrics: dict[str, float | int | bool | str | None]) -> float:
    strong_score = _task_duplicate_score_from_metrics(metrics)
    if strong_score:
        return strong_score

    title_ratio = float(metrics["title_ratio"])
    focus_overlap = float(metrics["focus_overlap"])
    shared_focus = int(metrics["shared_focus"])
    action_compatible = bool(metrics["action_compatible"])
    context_overlap = float(metrics["context_overlap"])
    due_overlap = float(metrics["due_overlap"])

    if action_compatible and shared_focus >= 1 and context_overlap >= 0.45:
        return 0.72
    if action_compatible and shared_focus >= 1 and title_ratio >= 0.55:
        return 0.64
    if context_overlap >= 0.68 and due_overlap >= 0.4:
        return 0.69
    if shared_focus >= 1 and focus_overlap >= 0.34 and title_ratio >= 0.45:
        return 0.6
    return 0.0


def _task_candidate_reason(metrics: dict[str, float | int | bool | str | None]) -> str:
    if metrics["exact_match"]:
        return "Same normalized task title."

    title_ratio = float(metrics["title_ratio"])
    focus_overlap = float(metrics["focus_overlap"])
    shared_focus = int(metrics["shared_focus"])
    action_compatible = bool(metrics["action_compatible"])
    context_overlap = float(metrics["context_overlap"])
    due_overlap = float(metrics["due_overlap"])

    if action_compatible and shared_focus >= 2 and focus_overlap >= 0.8:
        return "Same action and focus terms."
    if context_overlap >= 0.78:
        return "Task context and notes strongly overlap."
    if due_overlap >= 0.9 and shared_focus >= 1:
        return "Very similar due hint and task focus."
    if action_compatible and shared_focus >= 1 and title_ratio >= 0.55:
        return "Likely the same task phrased differently."
    if shared_focus >= 1:
        return "Overlapping task subject."
    return "Related wording worth reviewing."


def _task_signature(title: str) -> tuple[str | None, set[str], str]:
    tokens = [_normalize_token(token) for token in re.findall(r"[a-z0-9]+", title.lower())]
    tokens = [token for token in tokens if token]
    normalized = " ".join(tokens)
    action = ACTION_ALIASES.get(tokens[0]) if tokens else None
    focus_tokens = {
        token
        for index, token in enumerate(tokens)
        if token not in TASK_STOPWORDS
        and token not in ACTION_ALIASES
        and token not in ACTION_ALIASES.values()
        and not (index == 0 and action is not None)
    }
    return action, focus_tokens, normalized


def _normalize_token(token: str) -> str:
    if token in TOKEN_ALIASES:
        return TOKEN_ALIASES[token]
    if token.endswith("ies") and len(token) > 4:
        return f"{token[:-3]}y"
    if token.endswith("ing") and len(token) > 5:
        return token[:-3]
    if token.endswith("ed") and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and len(token) > 4 and not token.endswith("ss"):
        return token[:-1]
    return token


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _context_overlap(
    existing_title: str,
    new_title: str,
    existing_notes: str | None,
    new_notes: str | None,
) -> float:
    existing_context = _context_tokens("\n".join(filter(None, [existing_title, existing_notes])))
    new_context = _context_tokens("\n".join(filter(None, [new_title, new_notes])))
    return _jaccard(existing_context, new_context)


def _due_hint_overlap(existing_due_hint: str | None, new_due_hint: str | None) -> float:
    existing_tokens = _context_tokens(existing_due_hint or "")
    new_tokens = _context_tokens(new_due_hint or "")
    if not existing_tokens or not new_tokens:
        return 0.0
    return _jaccard(existing_tokens, new_tokens)


def _context_tokens(text: str) -> set[str]:
    return {
        normalized
        for raw_token in re.findall(r"[a-z0-9]+", text.lower())
        for token in [_normalize_token(raw_token)]
        for normalized in [ACTION_ALIASES.get(token, token)]
        if normalized
        and normalized not in CONTEXT_STOPWORDS
    }


def _merge_task_notes(existing: str | None, incoming: str | None) -> str | None:
    if not incoming:
        return existing
    if not existing:
        return incoming

    existing_clean = existing.strip()
    incoming_clean = incoming.strip()
    if not existing_clean:
        return incoming_clean
    if not incoming_clean:
        return existing_clean
    if incoming_clean in existing_clean:
        return existing_clean
    if existing_clean in incoming_clean:
        return incoming_clean

    return f"{existing_clean}\n\n---\nMerged duplicate context\n\n{incoming_clean}"


def _shopping_key(name: str) -> str:
    tokens = [
        _normalize_token(token)
        for token in re.findall(r"[a-z0-9]+", name.lower())
    ]
    normalized = [
        token
        for token in tokens
        if token and token not in SHOPPING_STOPWORDS
    ]
    if not normalized:
        return name.strip().lower()
    return " ".join(normalized)


def _merge_optional_detail(existing: str | None, incoming: str | None) -> str | None:
    if incoming and not existing:
        return incoming
    if existing and not incoming:
        return existing
    if not existing and not incoming:
        return None
    existing_clean = existing.strip() if existing else ""
    incoming_clean = incoming.strip() if incoming else ""
    if not incoming_clean:
        return existing_clean or None
    if not existing_clean:
        return incoming_clean
    return incoming_clean if len(incoming_clean) > len(existing_clean) else existing_clean


def _merge_shopping_notes(existing: str | None, incoming: str | None) -> str | None:
    if not incoming:
        return existing
    if not existing:
        return incoming

    existing_clean = existing.strip()
    incoming_clean = incoming.strip()
    if not existing_clean:
        return incoming_clean
    if not incoming_clean:
        return existing_clean
    if incoming_clean in existing_clean:
        return existing_clean
    if existing_clean in incoming_clean:
        return incoming_clean
    return f"{existing_clean}\n\nAdditional context\n{incoming_clean}"
