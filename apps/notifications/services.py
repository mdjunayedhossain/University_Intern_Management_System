"""Dashboard + email notifications (STU-UR9, NF8). Called by every feature app."""

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Notification

logger = logging.getLogger(__name__)

# Reserved top-level domains (RFC 2606/6761) used by demo and test accounts: never emailed, so real
# SMTP servers are not asked to deliver to addresses that cannot exist (no bounces).
UNDELIVERABLE_TLDS = ('.local', '.test', '.invalid', '.example', '.localhost')


def is_deliverable(address):
    domain = (address or '').rsplit('@', 1)[-1].lower()
    return bool(address) and '@' in address and not domain.endswith(UNDELIVERABLE_TLDS)


def notify(recipient, event_type, title, message, link='', send_email=True):
    """
    Create a dashboard notification and email it right after the transaction commits.

    Email failures are logged and retried later by ``manage.py send_pending_emails`` (D-006).
    """
    from apps.core.site import site_settings
    notification = Notification.objects.create(
        recipient=recipient, event_type=event_type, title=title[:200], message=message, link=link[:255],
        send_email=send_email and site_settings().email_notifications and is_deliverable(recipient.email),
    )
    if notification.send_email:
        transaction.on_commit(lambda: deliver_email(notification.pk))
    return notification


def notify_many(recipients, event_type, title, message, link='', send_email=True):
    return [notify(r, event_type, title, message, link, send_email) for r in recipients]


def deliver_email(notification_id):
    """Send the email for one notification. Returns True when sent."""
    notification = Notification.objects.select_related('recipient').filter(pk=notification_id).first()
    if notification is None or not notification.send_email or notification.emailed_at:
        return False
    user = notification.recipient
    url = f'{settings.SITE_URL}{notification.link}' if notification.link else ''
    try:
        from .emails import send_branded_email
        send_branded_email(to=user.email, subject=notification.title, template='notification', context={
            'name': user.get_full_name() or user.username, 'title': notification.title,
            'message': notification.message, 'url': url, 'action_label': 'View in the portal',
            'preheader': notification.message[:120],
        })
    except Exception:  # SMTP problems must never break the request
        logger.exception('Email for notification %s failed', notification.pk)
        return False
    Notification.objects.filter(pk=notification.pk).update(emailed_at=timezone.now())
    return True


def send_pending_emails(limit=200):
    """Retry emails that were not delivered yet. Returns the number sent."""
    pending = Notification.objects.filter(send_email=True, emailed_at__isnull=True).order_by('created_at')
    return sum(1 for pk in pending.values_list('pk', flat=True)[:limit] if deliver_email(pk))


def mark_read(*, user, notification_id):
    notification = Notification.objects.get(pk=notification_id, recipient=user)
    notification.mark_read()
    return notification


def mark_all_read(*, user):
    return Notification.objects.filter(recipient=user, is_read=False).update(is_read=True, read_at=timezone.now())
