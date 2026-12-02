"""Branded emails: an HTML version with a plain-text alternative, built from templates/emails/ (FB-006)."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_branded_email(*, to, subject, template, context):
    """Render ``emails/<template>.txt`` and ``.html`` with the site settings and send both parts."""
    from apps.core.site import site_settings
    site = site_settings()
    ctx = {'site': site, 'subject': subject, **context}
    text = render_to_string(f'emails/{template}.txt', ctx).strip() + '\n'
    html = render_to_string(f'emails/{template}.html', ctx)
    message = EmailMultiAlternatives(subject=f'[{site.system_name}] {subject}', body=text,
                                     from_email=settings.DEFAULT_FROM_EMAIL, to=[to])
    message.attach_alternative(html, 'text/html')
    message.send()
