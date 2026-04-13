"""Simple ICS (iCalendar) parser — no external dependencies required."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError  # Python 3.9+
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore
    ZoneInfoNotFoundError = Exception  # type: ignore


@dataclass
class IcsEvent:
    uid: str
    title: str
    start: datetime
    end: datetime
    location: str | None
    description: str | None
    organizer: str | None
    status: str          # CONFIRMED | TENTATIVE | CANCELLED
    all_day: bool
    cancelled: bool      # True when METHOD:CANCEL or STATUS:CANCELLED


def parse_ics(data: bytes) -> list[IcsEvent]:
    """Parse raw ICS bytes and return a list of calendar events."""
    text = data.decode("utf-8", errors="replace")
    # Unfold continuation lines (RFC 5545 §3.1)
    text = re.sub(r"\r?\n[ \t]", "", text)

    method = "PUBLISH"
    events: list[IcsEvent] = []
    current: dict[str, tuple[dict, str]] = {}
    in_vevent = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line == "BEGIN:VEVENT":
            in_vevent = True
            current = {}
            continue
        if line == "END:VEVENT":
            in_vevent = False
            ev = _build_event(current, method)
            if ev:
                events.append(ev)
            continue

        try:
            name, params, value = _parse_line(line)
        except Exception:
            continue

        if not in_vevent:
            if name == "METHOD":
                method = value.strip().upper()
        else:
            current[name] = (params, value)

    return events


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_line(line: str) -> tuple[str, dict, str]:
    colon = line.index(":")
    name_part = line[:colon]
    value = line[colon + 1:]
    parts = name_part.split(";")
    name = parts[0].upper()
    params: dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.upper()] = v.strip('"')
    return name, params, value


def _parse_dt(value: str, params: dict) -> tuple[datetime, bool]:
    """Return (utc-aware datetime, is_all_day)."""
    value = value.strip()
    # All-day: VALUE=DATE or 8-digit YYYYMMDD
    if params.get("VALUE") == "DATE" or (len(value) == 8 and value.isdigit()):
        dt = datetime.strptime(value, "%Y%m%d")
        return dt.replace(tzinfo=timezone.utc), True
    # UTC — ends with Z
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc), False
    # TZID parameter — use zoneinfo if available
    local = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    tzid = params.get("TZID")
    if tzid and ZoneInfo is not None:
        try:
            return local.replace(tzinfo=ZoneInfo(tzid)).astimezone(timezone.utc), False
        except (ZoneInfoNotFoundError, Exception):
            pass
    return local.replace(tzinfo=timezone.utc), False


def _build_event(props: dict, method: str) -> IcsEvent | None:
    uid_entry = props.get("UID")
    if not uid_entry:
        return None
    uid = uid_entry[1].strip()

    dtstart = props.get("DTSTART")
    if not dtstart:
        return None

    start, all_day = _parse_dt(dtstart[1], dtstart[0])
    dtend = props.get("DTEND")
    end = _parse_dt(dtend[1], dtend[0])[0] if dtend else start

    summary = (props.get("SUMMARY") or (None, ""))[1].strip() or "(no title)"
    location_raw = (props.get("LOCATION") or (None, None))[1]
    description_raw = (props.get("DESCRIPTION") or (None, None))[1]

    organizer_raw = (props.get("ORGANIZER") or (None, None))[1]
    organizer = None
    if organizer_raw:
        m = re.search(r"mailto:([^\s;:]+)", organizer_raw, re.IGNORECASE)
        organizer = m.group(1) if m else organizer_raw

    status = (props.get("STATUS") or (None, "CONFIRMED"))[1].strip().upper()
    cancelled = method == "CANCEL" or status == "CANCELLED"

    return IcsEvent(
        uid=uid,
        title=summary,
        start=start,
        end=end,
        location=location_raw.strip() if location_raw else None,
        description=description_raw.strip() if description_raw else None,
        organizer=organizer,
        status=status,
        all_day=all_day,
        cancelled=cancelled,
    )
