"""Shared template tags: status pills, AI badge, Journey Rail, query-string helper (DESIGN.md §5, §11)."""

import zlib

from django import template
from django.utils.html import format_html

from apps.core.files import file_url as _file_url

register = template.Library()

TONES = {
    'waiting': {'PENDING', 'APPLIED', 'DRAFT', 'PROPOSED', 'NOT SUBMITTED', 'WAITING'},
    'progress': {'SHORTLISTED', 'SCHEDULED', 'RESCHEDULE_REQUESTED', 'RUNNING', 'SUBMITTED', 'IN REVIEW'},
    'success': {'APPROVED', 'SELECTED', 'ACTIVE', 'CONFIRMED', 'COMPLETED', 'OPEN', 'SUCCESS', 'RECOMMEND',
                'EXCELLENT', 'GOOD', 'REVIEWED', 'ON TIME', 'VISIBLE', 'ISSUED', 'PUBLISHED'},
    'attention': {'REVISION', 'ON_HOLD', 'LATE', 'SATISFACTORY', 'NEED IMPROVEMENT', 'OVERDUE', 'DUE SOON'},
    'negative': {'REJECTED', 'SUSPENDED', 'CANCELLED', 'WITHDRAWN', 'TERMINATED', 'BAD', 'POOR', 'DECLINED',
                 'FAILED', 'NOT_RECOMMEND', 'DEACTIVATED', 'HIDDEN'},
    'closed': {'CLOSED', 'ARCHIVED'},
}


def tone_for(value):
    key = str(value or '').strip().upper()
    for tone, values in TONES.items():
        if key in values:
            return tone
    return 'waiting'


@register.simple_tag
def status_pill(value, label=None):
    """Status pill with dot + text, never colour alone (DESIGN.md §5)."""
    text = label or str(value or '').replace('_', ' ').capitalize()
    return format_html('<span class="uims-pill uims-pill--{}"><span class="uims-pill__dot" aria-hidden="true">'
                       '</span>{}</span>', tone_for(value), text)


@register.filter
def tone(value):
    return tone_for(value)


@register.simple_tag
def ai_badge(text='AI generated'):
    """Violet badge marking AI output (NF4)."""
    return format_html('<span class="uims-ai-badge" title="Check this before using it" tabindex="0">'
                       '<svg class="uims-icon" aria-hidden="true"><use href="#i-sparkle"></use></svg>{}</span>', text)


@register.simple_tag
def icon(name, extra_class=''):
    return format_html('<svg class="uims-icon {}" aria-hidden="true"><use href="#i-{}"></use></svg>', extra_class, name)


@register.simple_tag(takes_context=True)
def qs(context, **changes):
    """Current query string with some keys replaced; empty values are dropped."""
    params = context['request'].GET.copy()
    for key, value in changes.items():
        if value in (None, ''):
            params.pop(key, None)
        else:
            params[key] = value
    encoded = params.urlencode()
    return f'?{encoded}' if encoded else '?'


@register.simple_tag
def file_url(kind, obj):
    return _file_url(kind, obj)


@register.inclusion_tag('partials/_journey_rail.html')
def journey_rail(rail, compact=False):
    return {'rail': rail, 'compact': compact}


@register.filter
def percent_width(value):
    """Clamp a number into a 0–100 CSS percentage string."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return '0%'
    return f'{max(0.0, min(100.0, number)):.1f}%'


@register.simple_tag
def avatar(user, size='md'):
    """Profile picture, or the user's initials when there is none."""
    if user is None:
        return ''
    initials = ((user.first_name[:1] or user.username[:1]) + user.last_name[:1]).upper()
    cls = f'uims-avatar uims-avatar--{size}'
    if getattr(user, 'avatar', None):
        from django.urls import reverse
        version = zlib.crc32(user.avatar.name.encode()) & 0xffffff
        url = reverse('core:file_download', args=['avatar', user.pk]) + f'?v={version}'
        return format_html('<img class="{} uims-avatar--img" src="{}" alt="" width="36" height="36" loading="lazy">', cls, url)
    return format_html('<span class="{}" aria-hidden="true">{}</span>', cls, initials)


@register.simple_tag
def asset(path):
    """Static URL with a version query (file modification time) so browsers fetch updated CSS/JS."""
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    url = static(path)
    found = finders.find(path)
    if found:
        import os
        url += f'?v={int(os.path.getmtime(found))}'
    return url


@register.filter
def lines(value):
    """Text with one item per line (optionally "- " bullets) -> list of clean items."""
    return [line.strip().lstrip('-*• ').strip() for line in str(value or '').splitlines() if line.strip().lstrip('-*• ').strip()]


@register.filter
def split_tags(value):
    """'python, django' -> ['python', 'django']"""
    return [part.strip() for part in str(value or '').replace('\n', ',').split(',') if part.strip()]


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None
