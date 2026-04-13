"""Calendar API - work calendar events from local SQLite."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from chaos_capture.api.dependencies import get_db
from chaos_capture.storage.sqlite import Database

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


class CalendarEventDto(BaseModel):
    id: str
    title: str
    start: str
    end: str
    allDay: bool
    location: str
    description: str
    source: str


@router.get("/work/events", response_model=list[CalendarEventDto])
def get_work_events(
    start: str = Query(..., description="ISO 8601 start datetime"),
    end: str = Query(..., description="ISO 8601 end datetime"),
    db: Database = Depends(get_db),
) -> list[CalendarEventDto]:
    """Return work calendar events in a neutral calendar format."""
    try:
        start_dt = datetime.fromisoformat(start.rstrip("Z")).replace(tzinfo=UTC)
        end_dt = datetime.fromisoformat(end.rstrip("Z")).replace(tzinfo=UTC)
    except ValueError:
        return []

    rows = db.get_work_calendar_events(start_dt, end_dt)
    return [
        CalendarEventDto(
            id=r["id"],
            title=r["title"],
            start=r["start_dt"],
            end=r["end_dt"],
            allDay=bool(r["all_day"]),
            location=r["location"] or "",
            description=r["description"] or "",
            source="work",
        )
        for r in rows
    ]
