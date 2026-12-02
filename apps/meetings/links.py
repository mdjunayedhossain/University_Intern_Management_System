"""
Meeting link provider (ARCHITECTURE §8.4, D-012). Provider ``manual``: the supervisor pastes the Zoom or
Google Meet link and UIMS validates it. API providers can be added here later without touching callers.
"""

from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_HOSTS = {
    'ZOOM': ('zoom.us', 'zoom.com'),
    'GOOGLE_MEET': ('meet.google.com',),
}


def create_link(platform, join_link):
    """Return the join link for a meeting, or raise ValidationError."""
    if settings.MEETING_LINK_PROVIDER != 'manual':
        raise ValidationError('This meeting link provider is not available.')
    link = (join_link or '').strip()
    if not link:
        raise ValidationError({'join_link': 'Paste the Zoom or Google Meet link for this meeting.'})
    parsed = urlparse(link)
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https':
        raise ValidationError({'join_link': 'The meeting link must start with https://'})
    allowed = ALLOWED_HOSTS.get(platform, ())
    if not any(host == h or host.endswith('.' + h) for h in allowed):
        names = {'ZOOM': 'a Zoom (zoom.us)', 'GOOGLE_MEET': 'a Google Meet (meet.google.com)'}
        raise ValidationError({'join_link': f'Enter {names.get(platform, "a valid")} link for this platform.'})
    return link
