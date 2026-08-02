"""Helpers for creating real Microsoft Teams meetings via Microsoft Graph."""

from datetime import datetime, timezone as dt_timezone
import json
import urllib.error
import urllib.request
from django.utils import timezone


class GraphAPIError(Exception):
    """Raised when Microsoft Graph returns an error response."""


def _parse_graph_datetime(value):
    """Parse Graph dateTime strings safely, including 7-digit fractional seconds."""
    if not value:
        return None

    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    # Graph can return 7 fractional digits; Python supports up to 6.
    if "." in normalized and "+" in normalized:
        left, tz_part = normalized.rsplit("+", 1)
        date_part, frac = left.split(".", 1)
        normalized = f"{date_part}.{frac[:6]}+{tz_part}"
    elif "." in normalized:
        date_part, frac = normalized.split(".", 1)
        normalized = f"{date_part}.{frac[:6]}"

    dt = datetime.fromisoformat(normalized)
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, dt_timezone.utc)
    return dt


def create_teams_meeting(access_token, subject, body, start_dt, end_dt, attendee_emails, timezone="UTC"):
    """Create a Calendar event with an online Teams meeting via `POST /me/events`.

    Returns a dict: {"graph_event_id": str, "join_url": str}.
    Raises `GraphAPIError` on any failure (auth, permissions, validation, network).
    """
    payload = {
        "subject": subject,
        "body": {"contentType": "Text", "content": body},
        "start": {"dateTime": start_dt.isoformat(), "timeZone": timezone},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": timezone},
        "attendees": [
            {
                "emailAddress": {"address": email},
                "type": "required",
            }
            for email in attendee_emails
        ],
        "isOnlineMeeting": True,
        "onlineMeetingProvider": "teamsForBusiness",
    }

    req = urllib.request.Request(
        "https://graph.microsoft.com/v1.0/me/events",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail).get("error", {}).get("message", detail)
        except (ValueError, AttributeError):
            pass
        raise GraphAPIError(f"Microsoft Graph rejected the request ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise GraphAPIError(f"Could not reach Microsoft Graph: {exc.reason}") from exc

    online_meeting = data.get("onlineMeeting") or {}
    return {
        "graph_event_id": data.get("id", ""),
        "join_url": online_meeting.get("joinUrl", ""),
    }


def get_attendee_availability(access_token, attendee_emails, start_dt, end_dt, interval_minutes=30, timezone_name="UTC"):
    """Fetch attendees' free/busy blocks from Graph `POST /me/calendar/getSchedule`."""
    payload = {
        "schedules": attendee_emails,
        "startTime": {"dateTime": start_dt.isoformat(), "timeZone": timezone_name},
        "endTime": {"dateTime": end_dt.isoformat(), "timeZone": timezone_name},
        "availabilityViewInterval": interval_minutes,
    }

    req = urllib.request.Request(
        "https://graph.microsoft.com/v1.0/me/calendar/getSchedule",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail).get("error", {}).get("message", detail)
        except (ValueError, AttributeError):
            pass
        raise GraphAPIError(f"Microsoft Graph availability lookup failed ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise GraphAPIError(f"Could not reach Microsoft Graph for availability: {exc.reason}") from exc

    schedules = []
    for entry in data.get("value", []):
        busy_items = []
        for item in entry.get("scheduleItems", []):
            start_value = ((item.get("start") or {}).get("dateTime"))
            end_value = ((item.get("end") or {}).get("dateTime"))
            start = _parse_graph_datetime(start_value)
            end = _parse_graph_datetime(end_value)
            if start and end:
                busy_items.append({"start": start, "end": end})
        schedules.append(
            {
                "email": entry.get("scheduleId", ""),
                "busy": busy_items,
                "error": (entry.get("error") or {}).get("message", ""),
            }
        )
    return schedules
