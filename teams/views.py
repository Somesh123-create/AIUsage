from datetime import datetime, timedelta

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views import View

from access_requests.models import Request
from accounts import msal_helper

from . import graph_helper
from .models import Meeting

DURATION_CHOICES = [15, 30, 45, 60]


def _parse_attendees(attendee_lines):
    seen = set()
    attendees = []
    for line in (attendee_lines or "").splitlines():
        email = line.strip()
        if not email:
            continue
        key = email.lower()
        if key in seen:
            continue
        seen.add(key)
        attendees.append(email)
    return attendees


def _merge_busy_blocks(blocks):
    if not blocks:
        return []
    ordered = sorted(blocks, key=lambda b: b["start"])
    merged = [ordered[0].copy()]
    for block in ordered[1:]:
        last = merged[-1]
        if block["start"] <= last["end"]:
            if block["end"] > last["end"]:
                last["end"] = block["end"]
            continue
        merged.append(block.copy())
    return merged


def _intersects(slot_start, slot_end, busy_blocks):
    for block in busy_blocks:
        if slot_start < block["end"] and slot_end > block["start"]:
            return True
    return False


def _build_suggested_slots(selected_start, day_end, duration_minutes, merged_busy):
    suggestions = []
    step = timedelta(minutes=15)
    duration = timedelta(minutes=duration_minutes)
    cursor = selected_start
    while cursor + duration <= day_end and len(suggestions) < 5:
        if not _intersects(cursor, cursor + duration, merged_busy):
            suggestions.append(cursor)
        cursor += step
    return suggestions


class ScheduleTeamsMeetingView(LoginRequiredMixin, UserPassesTestMixin, View):
    """Staff-only slide-over panel to schedule a real Microsoft Teams meeting for a ticket."""

    def test_func(self):
        return self.request.user.is_staff

    def _is_htmx(self):
        return self.request.headers.get("HX-Request") == "true"

    def _default_attendees(self, ticket):
        attendees = [ticket.requester.email]
        attendees += [u.email for u in ticket.proposed_users.all()]
        # de-duplicate while preserving order
        seen = set()
        unique = []
        for email in attendees:
            if email and email.lower() not in seen:
                seen.add(email.lower())
                unique.append(email)
        return unique

    def _default_start(self):
        start = timezone.now() + timedelta(days=1)
        return start.replace(hour=10, minute=0, second=0, microsecond=0)

    def _build_context(self, ticket, access_token, error=None):
        default_start = self._default_start()
        return {
            "ticket": ticket,
            "connected": bool(access_token),
            "duration_choices": DURATION_CHOICES,
            "default_date": default_start.strftime("%Y-%m-%d"),
            "default_time": default_start.strftime("%H:%M"),
            "default_subject": f"AI access review — Request #{ticket.pk} · {ticket.tool_platform}",
            "default_agenda": (
                f"Requestor: {ticket.requester.get_full_name() or ticket.requester.email}\n"
                f"Business group: {ticket.business_group or '—'}\n"
                f"Business unit: {ticket.business_unit or '—'}\n"
                f"Seats requested: {ticket.license_count}\n"
                f"Subscription: {ticket.display_subscription}\n\n"
                "Purpose of this meeting: review and finalize the AI tool access approval."
            ),
            "default_attendees": "\n".join(self._default_attendees(ticket)),
            "availability_error": None,
            "error": error,
        }

    def get(self, request, request_id, *args, **kwargs):
        ticket = get_object_or_404(Request, pk=request_id)
        access_token = msal_helper.get_token_silent(request)
        context = self._build_context(ticket, access_token)
        template = "teams/_schedule_panel.html" if self._is_htmx() else "teams/schedule.html"
        return render(request, template, context)

    def post(self, request, request_id, *args, **kwargs):
        ticket = get_object_or_404(Request, pk=request_id)
        access_token = msal_helper.get_token_silent(request)

        if not access_token:
            context = self._build_context(ticket, access_token)
            return render(request, "teams/_schedule_panel.html", context)

        subject = request.POST.get("subject", "").strip()
        agenda = request.POST.get("agenda", "").strip()
        date_str = request.POST.get("date", "")
        time_str = request.POST.get("time", "")
        duration = int(request.POST.get("duration", 30))
        attendee_lines = request.POST.get("attendees", "")
        attendees = _parse_attendees(attendee_lines)

        try:
            naive_start = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except ValueError:
            context = self._build_context(ticket, access_token, error="Please provide a valid date and time.")
            return render(request, "teams/_schedule_panel.html", context)

        start_dt = timezone.make_aware(naive_start)
        end_dt = start_dt + timedelta(minutes=duration)

        try:
            result = graph_helper.create_teams_meeting(
                access_token,
                subject=subject,
                body=agenda,
                start_dt=start_dt,
                end_dt=end_dt,
                attendee_emails=attendees,
            )
        except graph_helper.GraphAPIError as exc:
            context = self._build_context(ticket, access_token, error=str(exc))
            return render(request, "teams/_schedule_panel.html", context)

        meeting = Meeting.objects.create(
            request=ticket,
            organizer=request.user,
            title=subject,
            agenda=agenda,
            start_datetime=start_dt,
            duration_minutes=duration,
            attendee_emails="\n".join(attendees),
            graph_event_id=result["graph_event_id"],
            join_url=result["join_url"],
        )

        response = render(
            request,
            "teams/_schedule_success.html",
            {
                "ticket": ticket,
                "meeting": meeting,
                "toast_message": f"Teams invite sent to {len(attendees)} attendee(s).",
            },
        )
        return response


class AttendeeAvailabilityView(LoginRequiredMixin, UserPassesTestMixin, View):
    """HTMX endpoint: show attendee calendar availability and suggested slots."""

    def test_func(self):
        return self.request.user.is_staff

    def post(self, request, request_id, *args, **kwargs):
        ticket = get_object_or_404(Request, pk=request_id)
        access_token = msal_helper.get_token_silent(request)
        if not access_token:
            return render(
                request,
                "teams/_availability_panel.html",
                {
                    "ticket": ticket,
                    "availability_error": "Connect your Microsoft account to check attendee availability.",
                    "attendee_summaries": [],
                    "suggested_slots": [],
                    "has_conflict": False,
                },
            )

        attendees = _parse_attendees(request.POST.get("attendees", ""))
        if not attendees:
            return render(
                request,
                "teams/_availability_panel.html",
                {
                    "ticket": ticket,
                    "availability_error": None,
                    "attendee_summaries": [],
                    "suggested_slots": [],
                    "has_conflict": False,
                    "availability_hint": "Add attendee emails to view calendar availability.",
                },
            )

        date_str = request.POST.get("date", "")
        time_str = request.POST.get("time", "")
        try:
            duration = int(request.POST.get("duration", 30))
        except (TypeError, ValueError):
            duration = 30
        duration = max(15, min(duration, 240))

        try:
            naive_start = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        except ValueError:
            return render(
                request,
                "teams/_availability_panel.html",
                {
                    "ticket": ticket,
                    "availability_error": "Pick a valid date and time to check availability.",
                    "attendee_summaries": [],
                    "suggested_slots": [],
                    "has_conflict": False,
                },
            )

        selected_start = timezone.make_aware(naive_start)
        selected_end = selected_start + timedelta(minutes=duration)
        day_start = selected_start.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = selected_start.replace(hour=23, minute=59, second=59, microsecond=0)

        try:
            availability_rows = graph_helper.get_attendee_availability(
                access_token,
                attendee_emails=attendees,
                start_dt=day_start,
                end_dt=day_end,
                interval_minutes=15,
            )
        except graph_helper.GraphAPIError as exc:
            return render(
                request,
                "teams/_availability_panel.html",
                {
                    "ticket": ticket,
                    "availability_error": str(exc),
                    "attendee_summaries": [],
                    "suggested_slots": [],
                    "has_conflict": False,
                },
            )

        all_busy = []
        attendee_summaries = []
        for row in availability_rows:
            busy_blocks = row.get("busy", [])
            all_busy.extend(busy_blocks)
            attendee_summaries.append(
                {
                    "email": row.get("email"),
                    "error": row.get("error", ""),
                    "busy_count": len(busy_blocks),
                    "busy_ranges": [
                        {
                            "start": block["start"].astimezone(timezone.get_current_timezone()).strftime("%H:%M"),
                            "end": block["end"].astimezone(timezone.get_current_timezone()).strftime("%H:%M"),
                        }
                        for block in busy_blocks
                    ],
                }
            )

        merged_busy = _merge_busy_blocks(all_busy)
        suggested_slots = _build_suggested_slots(selected_start, day_end, duration, merged_busy)
        has_conflict = _intersects(selected_start, selected_end, merged_busy)

        return render(
            request,
            "teams/_availability_panel.html",
            {
                "ticket": ticket,
                "availability_error": None,
                "attendee_summaries": attendee_summaries,
                "suggested_slots": suggested_slots,
                "has_conflict": has_conflict,
                "duration": duration,
                "selected_start": selected_start,
            },
        )
