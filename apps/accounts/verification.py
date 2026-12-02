"""
Email verification codes for password reset and password change (FB-006).

- 6-digit code from ``secrets``; only a salted hash is stored (Django password hasher).
- Valid for CODE_MINUTES, single use, at most MAX_ATTEMPTS wrong tries.
- At most one new code per RESEND_SECONDS and MAX_PER_HOUR per user and purpose.
- Security emails are sent even when notification emails are switched off.
"""

import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.notifications.services import is_deliverable

from .models import VerificationCode

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
MAX_PER_HOUR = 5

INTROS = {
    VerificationCode.Purpose.PASSWORD_RESET: 'We received a request to reset the password for your account. '
                                             'Use the code below to choose a new password.',
    VerificationCode.Purpose.PASSWORD_CHANGE: 'You asked to change the password for your account. '
                                              'To confirm that this email address belongs to you, enter the code below.',
}

SUBJECTS = {
    VerificationCode.Purpose.PASSWORD_RESET: 'Your password reset code',
    VerificationCode.Purpose.PASSWORD_CHANGE: 'Confirm your password change',
}


def issue_code(user, purpose):
    """
    Create and email a new code. Returns (sent_by_email, dev_code). ``dev_code`` is only set in DEBUG for
    reserved demo addresses (e.g. *.local) that cannot receive email, so demos still work locally.
    Raises ValidationError when codes are requested too often.
    """
    now = timezone.now()
    recent = VerificationCode.objects.filter(user=user, purpose=purpose, created_at__gte=now - timedelta(hours=1))
    if recent.filter(created_at__gte=now - timedelta(seconds=RESEND_SECONDS)).exists():
        raise ValidationError('A code was sent less than a minute ago. Please wait before asking for a new one.')
    if recent.count() >= MAX_PER_HOUR:
        raise ValidationError('Too many codes were requested. Please try again in an hour.')
    code = f'{secrets.randbelow(1_000_000):06d}'
    with transaction.atomic():
        VerificationCode.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=now)
        VerificationCode.objects.create(user=user, purpose=purpose, code_hash=make_password(code),
                                        expires_at=now + timedelta(minutes=CODE_MINUTES))
    if not is_deliverable(user.email):
        return False, (code if settings.DEBUG else None)
    from apps.notifications.emails import send_branded_email
    try:
        send_branded_email(to=user.email, subject=SUBJECTS[purpose], template='verification_code', context={
            'name': user.get_full_name() or user.username, 'code': code, 'minutes': CODE_MINUTES,
            'intro': INTROS[purpose],
            'preheader': f'Your verification code is {code}. It expires in {CODE_MINUTES} minutes.',
        })
    except Exception:  # never reveal SMTP errors to the visitor
        logger.exception('Verification email to user %s failed', user.pk)
        raise ValidationError('The code could not be emailed right now. Please try again in a few minutes.')
    return True, None


def use_code(user, purpose, code):
    """
    Check ``code`` for ``user``; mark it used on success. Raises ValidationError with a safe message.
    The wrong-attempt counter is committed *before* the error is raised, so it is never rolled back
    by the caller's transaction (otherwise codes could be guessed without limit).
    """
    message = 'The code is wrong or has expired. Ask for a new code.'
    with transaction.atomic():
        entry = VerificationCode.objects.select_for_update().filter(
            user=user, purpose=purpose, used_at__isnull=True).order_by('-created_at').first()
        if entry is None or entry.expires_at < timezone.now() or entry.attempts >= MAX_ATTEMPTS:
            error = message
        elif not check_password((code or '').strip(), entry.code_hash):
            entry.attempts += 1
            entry.save(update_fields=['attempts'])
            left = MAX_ATTEMPTS - entry.attempts
            error = f'The code is wrong. {left} attempt{"s" if left != 1 else ""} left.' if left else message
        else:
            entry.used_at = timezone.now()
            entry.save(update_fields=['used_at'])
            error = None
    if error:
        raise ValidationError(error)
    return entry
