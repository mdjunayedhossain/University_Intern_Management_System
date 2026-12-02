"""Unread count and latest notifications for the top-bar bell (DESIGN.md §3.10)."""

from .models import Notification


def notifications(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or not user.is_approved:
        return {}
    qs = Notification.objects.filter(recipient=user)
    return {
        'unread_notification_count': qs.filter(is_read=False).count(),
        'latest_notifications': list(qs[:5]),
    }
