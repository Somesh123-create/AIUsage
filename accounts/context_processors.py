from .notifications import get_header_notifications


def notification_header(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"header_notifications": [], "header_notification_unread_count": 0}

    payload = get_header_notifications(request.user)
    return {
        "header_notifications": payload["items"],
        "header_notification_unread_count": payload["unread_count"],
    }