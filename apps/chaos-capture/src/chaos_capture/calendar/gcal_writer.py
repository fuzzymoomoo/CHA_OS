"""Push ICS events to Google Calendar via REST API."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .google_token_store import GoogleTokenStore
from .ics_processor import IcsEvent

log = logging.getLogger(__name__)

GCAL_BASE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


class GCalWriter:
    def __init__(self, token_store: GoogleTokenStore) -> None:
        self._store = token_store

    def sync_event(self, event: IcsEvent) -> bool:
        """Create, update, or delete an event on Google Calendar. Returns True on success."""
        token = self._store.get_access_token()
        if not token:
            log.warning("No Google token available, skipping calendar sync")
            return False

        try:
            if event.cancelled:
                return self._delete_event(token, event.uid)

            existing = self._find_by_ical_uid(token, event.uid)
            if existing:
                return self._update_event(token, existing["id"], event)
            else:
                return self._create_event(token, event)
        except Exception:
            log.exception("Failed to sync event %s to Google Calendar", event.uid)
            return False

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _event_body(self, event: IcsEvent) -> dict[str, Any]:
        body: dict[str, Any] = {
            "iCalUID": event.uid,
            "summary": event.title,
        }
        if event.all_day:
            body["start"] = {"date": event.start.strftime("%Y-%m-%d")}
            body["end"] = {"date": event.end.strftime("%Y-%m-%d")}
        else:
            body["start"] = {"dateTime": event.start.isoformat(), "timeZone": "UTC"}
            body["end"] = {"dateTime": event.end.isoformat(), "timeZone": "UTC"}

        if event.location:
            body["location"] = event.location
        if event.description:
            body["description"] = event.description
        if event.organizer:
            body["organizer"] = {"email": event.organizer}
        return body

    def _find_by_ical_uid(self, token: str, uid: str) -> dict | None:
        resp = httpx.get(
            GCAL_BASE,
            params={"iCalUID": uid, "maxResults": "1"},
            headers=self._headers(token),
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        items = resp.json().get("items", [])
        return items[0] if items else None

    def _create_event(self, token: str, event: IcsEvent) -> bool:
        body = self._event_body(event)
        resp = httpx.post(
            GCAL_BASE,
            json=body,
            headers=self._headers(token),
            timeout=15,
        )
        if resp.status_code in (200, 201):
            log.info("Created Google Calendar event: %s", event.title)
            return True
        log.warning("Failed to create event %s: %s %s", event.uid, resp.status_code, resp.text[:200])
        return False

    def _update_event(self, token: str, google_event_id: str, event: IcsEvent) -> bool:
        body = self._event_body(event)
        body.pop("iCalUID", None)  # Can't update iCalUID
        resp = httpx.patch(
            f"{GCAL_BASE}/{google_event_id}",
            json=body,
            headers=self._headers(token),
            timeout=15,
        )
        if resp.status_code == 200:
            log.info("Updated Google Calendar event: %s", event.title)
            return True
        log.warning("Failed to update event %s: %s %s", event.uid, resp.status_code, resp.text[:200])
        return False

    def _delete_event(self, token: str, uid: str) -> bool:
        existing = self._find_by_ical_uid(token, uid)
        if not existing:
            log.info("Event %s not found on Google Calendar, nothing to delete", uid)
            return True  # Already gone
        resp = httpx.delete(
            f"{GCAL_BASE}/{existing['id']}",
            headers=self._headers(token),
            timeout=15,
        )
        if resp.status_code in (200, 204):
            log.info("Deleted Google Calendar event: %s", uid)
            return True
        log.warning("Failed to delete event %s: %s %s", uid, resp.status_code, resp.text[:200])
        return False
