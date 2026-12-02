"""Admin account management: approve, reject, suspend, reactivate, delete, change role (ADM-UR2, BR1, NF7)."""

from django.contrib.admin.utils import NestedObjects
from django.core.exceptions import ValidationError
from django.db import DEFAULT_DB_ALIAS, transaction
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.reports.services import record_audit

from .models import User

S = User.ApprovalStatus

# DESIGN.md §6: allowed approval transitions per action.
TRANSITIONS = {
    'approve': ({S.PENDING}, S.APPROVED, 'ACCOUNT_APPROVED'),
    'reject': ({S.PENDING}, S.REJECTED, 'ACCOUNT_REJECTED'),
    'suspend': ({S.APPROVED}, S.SUSPENDED, 'ACCOUNT_SUSPENDED'),
    'reactivate': ({S.SUSPENDED}, S.APPROVED, 'ACCOUNT_REACTIVATED'),
}

MESSAGES = {
    'approve': ('Your UIMS account is approved', 'Your account has been approved. You can now log in.'),
    'reject': ('Your UIMS registration was rejected', 'Your registration was rejected by the university admin.'),
    'suspend': ('Your UIMS account is suspended', 'Your account was suspended by the university admin.'),
    'reactivate': ('Your UIMS account is active again', 'Your account was reactivated. You can log in again.'),
}


def _require_admin(actor):
    if not (actor.is_authenticated and actor.is_uims_admin and actor.is_approved):
        raise ValidationError('Only the university admin can manage accounts.')


@transaction.atomic
def change_approval(*, actor, user, action, remark='', request=None):
    """Apply one approval action to ``user``; audits and notifies (Q25: account result is notified)."""
    _require_admin(actor)
    if action not in TRANSITIONS:
        raise ValidationError('Unknown action.')
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.pk == actor.pk:
        raise ValidationError('You cannot change the status of your own account.')
    if not user.is_active:
        raise ValidationError('This account has been deleted (deactivated).')
    allowed_from, target, audit_action = TRANSITIONS[action]
    if user.approval_status not in allowed_from:
        raise ValidationError(f'A {user.get_approval_status_display().lower()} account cannot be changed this way.')
    old = user.approval_status
    user.approval_status = target
    if target == S.APPROVED:
        user.approved_by = actor
        user.approved_at = timezone.now()
    user.save(update_fields=['approval_status', 'approved_by', 'approved_at'])
    record_audit(actor, audit_action, user, old={'approval_status': old},
                 new={'approval_status': target, 'remark': remark}, request=request)
    title, message = MESSAGES[action]
    if remark:
        message += f' Remark: {remark}'
    notify(user, Notification.EventType.ACCOUNT, title, message, reverse('accounts:login'))
    return user


@transaction.atomic
def delete_account(*, actor, user, request=None):
    """Soft delete (D-009, Q20): deactivate the account and keep history."""
    _require_admin(actor)
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.pk == actor.pk:
        raise ValidationError('You cannot delete your own account.')
    if not user.is_active:
        raise ValidationError('This account is already deleted.')
    user.is_active = False
    user.save(update_fields=['is_active'])
    record_audit(actor, 'ACCOUNT_DELETED', user, old={'is_active': True}, new={'is_active': False}, request=request)
    return user


PROFILE_ATTRS = {
    User.Role.STUDENT: 'student_profile',
    User.Role.UNIVERSITY_SUPERVISOR: 'university_supervisor_profile',
    User.Role.COMPANY_SUPERVISOR: 'company_supervisor_profile',
}


def _current_profile(user):
    attr = PROFILE_ATTRS.get(user.role)
    return getattr(user, attr, None) if attr else None


def profile_has_records(profile):
    """True when deleting the profile would remove or be blocked by other records."""
    collector = NestedObjects(using=DEFAULT_DB_ALIAS)
    collector.collect([profile])
    if collector.protected:
        return True
    flat = []

    def walk(items):
        for item in items:
            if isinstance(item, list):
                walk(item)
            else:
                flat.append(item)

    walk(collector.nested())
    return any(obj != profile for obj in flat)


@transaction.atomic
def change_role(*, actor, user, new_role, department=None, student_id='', company=None, request=None):
    """
    ADM-SR2.3 with Q19 rule: allowed only when the user's current role profile has no linked records.
    The old profile is replaced by a profile for the new role.
    """
    from apps.profiles.models import CompanySupervisorProfile, StudentProfile, UniversitySupervisorProfile

    _require_admin(actor)
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.pk == actor.pk:
        raise ValidationError('You cannot change your own role.')
    if new_role == user.role:
        raise ValidationError('The user already has this role.')
    profile = _current_profile(user)
    if profile is not None:
        if profile_has_records(profile):
            raise ValidationError('This user already has internship records for the current role, so the role '
                                  'cannot be changed. Create a new account instead.')
        profile.delete()
    old_role = user.role
    if new_role == User.Role.STUDENT:
        new_profile = StudentProfile(user=user, student_id=student_id.strip().upper(), department=department)
    elif new_role == User.Role.UNIVERSITY_SUPERVISOR:
        new_profile = UniversitySupervisorProfile(user=user, department=department)
    elif new_role == User.Role.COMPANY_SUPERVISOR:
        new_profile = CompanySupervisorProfile(user=user, company=company)
    else:
        new_profile = None
    if new_profile is not None:
        new_profile.full_clean()
        new_profile.save()
    user.role = new_role
    user.save(update_fields=['role'])
    record_audit(actor, 'ROLE_CHANGED', user, old={'role': old_role}, new={'role': new_role}, request=request)
    notify(user, Notification.EventType.ACCOUNT, 'Your UIMS role changed',
           f'Your role is now {user.get_role_display()}.', reverse('core:dashboard'))
    return user
