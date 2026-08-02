from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from access_requests.models import Request

from .models import Notification, NotificationPreference


User = get_user_model()


def get_notification_preferences(user):
    preferences, _ = NotificationPreference.objects.get_or_create(user=user)
    return preferences


def user_allows_notification(user, preference_field=None):
    if not preference_field:
        return True
    preferences = get_notification_preferences(user)
    return bool(getattr(preferences, preference_field, True))


def create_notification(
    *,
    recipient,
    notification_type,
    title,
    body="",
    action_label="",
    action_url="",
    related_request=None,
    metadata=None,
    dedupe_key="",
    preference_field=None,
):
    if not recipient.is_active or not user_allows_notification(recipient, preference_field):
        return None

    payload = {
        "notification_type": notification_type,
        "title": title,
        "body": body,
        "action_label": action_label,
        "action_url": action_url,
        "related_request": related_request,
        "metadata": metadata or {},
    }
    if dedupe_key:
        notification, _ = Notification.objects.get_or_create(
            recipient=recipient,
            dedupe_key=dedupe_key,
            defaults=payload,
        )
        return notification
    return Notification.objects.create(recipient=recipient, dedupe_key="", **payload)


def calculate_request_renewal_details(request_obj, today=None):
    today = today or timezone.localdate()
    assigned_at = request_obj.decision_at or request_obj.created_at
    assigned_date = timezone.localtime(assigned_at).date() if timezone.is_aware(assigned_at) else assigned_at.date()
    cycle_days = 365 if request_obj.billing_cycle == "Annual" else 30
    renewal_date = assigned_date + timedelta(days=cycle_days)
    days_until_renewal = (renewal_date - today).days
    return {
        "assigned_date": assigned_date,
        "renewal_date": renewal_date,
        "days_until_renewal": days_until_renewal,
        "is_renewing_soon": 0 <= days_until_renewal <= 10,
    }


def ensure_subscription_renewal_notifications(user):
    if user.is_staff or not user_allows_notification(user, "subscription_expiry_reminders"):
        return

    approved_requests = Request.objects.filter(requester=user, status="approved").order_by("-decision_at", "-created_at")
    for request_obj in approved_requests:
        renewal = calculate_request_renewal_details(request_obj)
        if not renewal["is_renewing_soon"]:
            continue
        dedupe_key = f"renewal:{user.pk}:{request_obj.pk}:{renewal['renewal_date'].isoformat()}"
        create_notification(
            recipient=user,
            notification_type=Notification.TYPE_SUBSCRIPTION_RENEWAL,
            title=f"{request_obj.display_subscription} expiring soon",
            body=(
                f"Your {request_obj.plan} license renews on "
                f"{renewal['renewal_date'].strftime('%b %d, %Y')} - {renewal['days_until_renewal']} day(s) left."
            ),
            action_label="Raise renewal request",
            action_url=reverse("requests:renew", args=[request_obj.pk]),
            related_request=request_obj,
            metadata={
                "renewal_date": renewal["renewal_date"].isoformat(),
                "days_until_renewal": renewal["days_until_renewal"],
            },
            dedupe_key=dedupe_key,
            preference_field="subscription_expiry_reminders",
        )


def get_header_notifications(user, limit=5):
    ensure_subscription_renewal_notifications(user)
    queryset = user.notifications.select_related("related_request").order_by("-created_at")
    return {
        "items": list(queryset[:limit]),
        "unread_count": queryset.filter(read_at__isnull=True).count(),
    }


def notify_staff_request_submitted(request_obj):
    if request_obj.renewal_of_id:
        title = f"Renewal request submitted for {request_obj.display_subscription}"
        body = f"{request_obj.requester.get_full_name() or request_obj.requester.username} requested a renewal review."
        notification_type = Notification.TYPE_RENEWAL_REQUEST
    else:
        title = f"New request submitted for {request_obj.display_subscription}"
        body = f"{request_obj.requester.get_full_name() or request_obj.requester.username} submitted AIR-{request_obj.pk}."
        notification_type = Notification.TYPE_REQUEST_SUBMITTED

    for staff_user in User.objects.filter(is_staff=True, is_active=True):
        create_notification(
            recipient=staff_user,
            notification_type=notification_type,
            title=title,
            body=body,
            action_label="Review request",
            action_url=reverse("requests:detail", args=[request_obj.pk]),
            related_request=request_obj,
            preference_field="request_status_updates",
        )


def notify_request_decision(request_obj):
    if request_obj.status == "clarify":
        notification_type = Notification.TYPE_REQUEST_CLARIFICATION
        title = f"AIR-{request_obj.pk} needs clarification"
        body = request_obj.decision_comment or "A reviewer has asked for more information on your request."
        action_label = "Reply in thread"
        preference_field = "clarification_requests"
    elif request_obj.status == "approved":
        notification_type = Notification.TYPE_REQUEST_APPROVED
        title = f"AIR-{request_obj.pk} approved"
        body = request_obj.decision_comment or "Your request was approved and can move to provisioning."
        action_label = "View request"
        preference_field = "approvals_and_provisioning"
    elif request_obj.status == "denied":
        notification_type = Notification.TYPE_REQUEST_DENIED
        title = f"AIR-{request_obj.pk} denied"
        body = request_obj.decision_comment or "Your request was denied."
        action_label = "View request"
        preference_field = "request_status_updates"
    else:
        return None

    return create_notification(
        recipient=request_obj.requester,
        notification_type=notification_type,
        title=title,
        body=body,
        action_label=action_label,
        action_url=reverse("requests:detail", args=[request_obj.pk]),
        related_request=request_obj,
        preference_field=preference_field,
    )


def notify_request_reply(request_obj, sender, action="reply"):
    if sender.is_staff:
        if request_obj.requester_id == sender.id:
            return None
        title = f"AIR-{request_obj.pk} needs clarification" if action == "clarify" or request_obj.status == "clarify" else f"AIR-{request_obj.pk} updated"
        body = f"{sender.get_full_name() or sender.username} sent a message on your request."
        return create_notification(
            recipient=request_obj.requester,
            notification_type=Notification.TYPE_REQUEST_CLARIFICATION if request_obj.status == "clarify" else Notification.TYPE_REQUEST_REPLY,
            title=title,
            body=body,
            action_label="Reply in thread",
            action_url=reverse("requests:detail", args=[request_obj.pk]),
            related_request=request_obj,
            preference_field="clarification_requests",
        )

    recipients = []
    if request_obj.reviewer_id and request_obj.reviewer_id != sender.id:
        recipients = [request_obj.reviewer]
    else:
        recipients = list(User.objects.filter(is_staff=True, is_active=True))

    created = []
    for recipient in recipients:
        if recipient.id == sender.id:
            continue
        notification = create_notification(
            recipient=recipient,
            notification_type=Notification.TYPE_REQUEST_REPLY,
            title=f"AIR-{request_obj.pk} has a new reply",
            body=f"{sender.get_full_name() or sender.username} replied to the request thread.",
            action_label="Open conversation",
            action_url=reverse("requests:detail", args=[request_obj.pk]),
            related_request=request_obj,
            preference_field="clarification_requests",
        )
        if notification:
            created.append(notification)
    return created