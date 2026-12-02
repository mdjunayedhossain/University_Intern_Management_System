"""Registration, profiles, company access and supervisor assignment workflows."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.reports.services import record_audit

from .models import Company, CompanySupervisorProfile, StudentProfile, SupervisorAssignment, UniversitySupervisorProfile


# --- Registration (STU-SR1.1–1.2, USV-SR1.1, CSV-SR1.1–1.3, BR1) ---------------------------------------------------

def _create_user(data, role):
    user = User(
        username=data['username'], email=data['email'], first_name=data['first_name'], last_name=data['last_name'],
        phone=data.get('phone', ''), role=role, approval_status=User.ApprovalStatus.PENDING,
    )
    user.set_password(data['password'])
    user.full_clean(exclude=['password'])
    user.save()
    return user


def _tell_admins(title, message, link):
    admins = User.objects.filter(role=User.Role.ADMIN, is_active=True, approval_status=User.ApprovalStatus.APPROVED)
    notify_many(admins, Notification.EventType.ACCOUNT, title, message, link, send_email=False)


@transaction.atomic
def register_student(*, data, student_id, department, batch=''):
    user = _create_user(data, User.Role.STUDENT)
    profile = StudentProfile(user=user, student_id=student_id, department=department, batch=batch)
    profile.full_clean()
    profile.save()
    _tell_admins('New student registration', f'{user.get_full_name()} ({student_id}) is waiting for approval.',
                 reverse('accounts:user_detail', args=[user.pk]))
    return user


@transaction.atomic
def register_university_supervisor(*, data, department, designation=''):
    user = _create_user(data, User.Role.UNIVERSITY_SUPERVISOR)
    from apps.core.site import site_settings
    profile = UniversitySupervisorProfile(user=user, department=department, designation=designation,
                                          max_students=site_settings().default_max_students)
    profile.full_clean()
    profile.save()
    _tell_admins('New university supervisor registration', f'{user.get_full_name()} is waiting for approval.',
                 reverse('accounts:user_detail', args=[user.pk]))
    return user


@transaction.atomic
def register_company_supervisor(*, data, designation='', existing_company=None, company_data=None):
    """Creates the user and either joins an approved company or creates a new one with a PENDING access request."""
    user = _create_user(data, User.Role.COMPANY_SUPERVISOR)
    if existing_company is not None:
        company = existing_company
    else:
        company = Company(**company_data, access_status=Company.AccessStatus.PENDING)
        company.full_clean()
        company.save()
    profile = CompanySupervisorProfile(user=user, company=company, designation=designation)
    profile.full_clean()
    profile.save()
    if existing_company is None:
        _tell_admins('New company access request', f'{company.name} requested access ({user.get_full_name()}).',
                     reverse('profiles:company_requests'))
    else:
        _tell_admins('New company supervisor registration',
                     f'{user.get_full_name()} wants to join {company.name}.', reverse('accounts:user_detail', args=[user.pk]))
    return user


# --- Company access (ADM-UR3, CSV-SR1.2–1.3) ------------------------------------------------------------------------

@transaction.atomic
def review_company_access(*, actor, company, approve, remark='', request=None):
    company = Company.objects.select_for_update().get(pk=company.pk)
    # PENDING -> APPROVED/REJECTED; a REJECTED company may later be approved after it contacts the admin.
    allowed = {Company.AccessStatus.PENDING} | ({Company.AccessStatus.REJECTED} if approve else set())
    if company.access_status not in allowed:
        raise ValidationError('This company access request was already reviewed.')
    old = company.access_status
    company.access_status = Company.AccessStatus.APPROVED if approve else Company.AccessStatus.REJECTED
    company.reviewed_by = actor
    company.reviewed_at = timezone.now()
    company.save(update_fields=['access_status', 'reviewed_by', 'reviewed_at'])
    record_audit(actor, 'COMPANY_ACCESS_APPROVED' if approve else 'COMPANY_ACCESS_REJECTED', company,
                 old={'access_status': old}, new={'access_status': company.access_status, 'remark': remark},
                 request=request)
    supervisors = [s.user for s in company.supervisors.select_related('user') if s.user.is_active]
    # The supervisor who registered the company is waiting on this one decision: approving the company also
    # approves their still-pending account, so they can log in straight away (BR1 is still met: an admin approved).
    company.accounts_approved = 0
    if approve:
        from apps.accounts.services import change_approval
        for user in supervisors:
            if user.approval_status == User.ApprovalStatus.PENDING:
                change_approval(actor=actor, user=user, action='approve', remark=remark, request=request)
                company.accounts_approved += 1
    verdict = 'approved' if approve else 'rejected'
    message = f'The access request for {company.name} was {verdict}.' + (f' Remark: {remark}' if remark else '')
    notify_many(supervisors, Notification.EventType.COMPANY_ACCESS, f'Company access {verdict}', message,
                reverse('accounts:login'))
    return company


# --- Supervisor limits and assignment (ADM-FR5, BR8) ---------------------------------------------------------------

@transaction.atomic
def set_max_students(*, actor, supervisor, max_students, request=None):
    supervisor = UniversitySupervisorProfile.objects.select_for_update().get(pk=supervisor.pk)
    if max_students < 1:
        raise ValidationError({'max_students': 'The limit must be at least 1.'})
    active = supervisor.assignments.filter(is_active=True).count()
    if max_students < active:
        raise ValidationError({'max_students': f'The supervisor already has {active} active students.'})
    old = supervisor.max_students
    supervisor.max_students = max_students
    supervisor.save(update_fields=['max_students'])
    record_audit(actor, 'SUPERVISOR_LIMIT_CHANGED', supervisor, old={'max_students': old},
                 new={'max_students': max_students}, request=request)
    return supervisor


@transaction.atomic
def assign_supervisors(*, actor, student, university_supervisor, company_supervisor=None, request=None):
    """
    Assign (or re-assign) a student's supervisors. One active assignment per student;
    BR8 limit checked with the supervisor row locked so concurrent requests cannot exceed it.
    """
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin can assign supervisors.')
    supervisor = UniversitySupervisorProfile.objects.select_for_update().get(pk=university_supervisor.pk)
    if not supervisor.user.is_active or not supervisor.user.is_approved:
        raise ValidationError('This university supervisor account is not active.')
    if company_supervisor is not None:
        placement = student.placements.filter(status__in=['ACTIVE', 'ON_HOLD']).select_related('internship').first()
        if placement and placement.internship.company_id != company_supervisor.company_id:
            raise ValidationError({'company_supervisor': 'The company supervisor must work at the student\'s placement company.'})
    current = SupervisorAssignment.objects.select_for_update().filter(student=student, is_active=True).first()
    if current and current.university_supervisor_id == supervisor.pk:
        old = {'company_supervisor': current.company_supervisor_id}
        current.company_supervisor = company_supervisor
        current.save(update_fields=['company_supervisor'])
        record_audit(actor, 'SUPERVISOR_ASSIGNED', current, old=old,
                     new={'company_supervisor': getattr(company_supervisor, 'pk', None)}, request=request)
        assignment = current
    else:
        active_count = SupervisorAssignment.objects.filter(university_supervisor=supervisor, is_active=True).count()
        if active_count >= supervisor.max_students:  # BR8
            raise ValidationError(f'{supervisor} has reached the maximum of {supervisor.max_students} students.')
        old = None
        if current:
            current.is_active = False
            current.save(update_fields=['is_active'])
            old = {'university_supervisor': current.university_supervisor_id, 'company_supervisor': current.company_supervisor_id}
        assignment = SupervisorAssignment(student=student, university_supervisor=supervisor,
                                          company_supervisor=company_supervisor, assigned_by=actor, is_active=True)
        assignment.full_clean()
        assignment.save()
        record_audit(actor, 'SUPERVISOR_ASSIGNED', assignment, old=old,
                     new={'student': student.pk, 'university_supervisor': supervisor.pk,
                          'company_supervisor': getattr(company_supervisor, 'pk', None)}, request=request)
        notify(supervisor.user, Notification.EventType.SYSTEM, 'New student assigned',
               f'{student.user.get_full_name()} ({student.student_id}) is now assigned to you.',
               reverse('profiles:my_students'))
    notify(student.user, Notification.EventType.SYSTEM, 'Supervisor assigned',
           f'Your university supervisor is {supervisor.user.get_full_name()}.', reverse('core:dashboard'))
    if company_supervisor is not None:
        notify(company_supervisor.user, Notification.EventType.SYSTEM, 'Intern assigned to you',
               f'{student.user.get_full_name()} is assigned to you as company supervisor.',
               reverse('internships:company_interns'), send_email=False)
    return assignment


@transaction.atomic
def end_assignment(*, actor, assignment, request=None):
    assignment = SupervisorAssignment.objects.select_for_update().get(pk=assignment.pk)
    if not assignment.is_active:
        raise ValidationError('This assignment has already ended.')
    assignment.is_active = False
    assignment.save(update_fields=['is_active'])
    record_audit(actor, 'SUPERVISOR_UNASSIGNED', assignment, old={'is_active': True}, new={'is_active': False},
                 request=request)
    return assignment


# --- Profiles (STU-SR1.4, USV-SR1.1, CSV-SR1.1) --------------------------------------------------------------------

@transaction.atomic
def update_user(*, user, user_data):
    for key, value in user_data.items():
        setattr(user, key, value)
    user.full_clean(exclude=['password'])
    user.save()
    return user


@transaction.atomic
def update_profile(*, user, user_data, profile, profile_data, company=None, company_data=None):
    for key, value in user_data.items():
        setattr(user, key, value)
    user.full_clean(exclude=['password'])
    user.save()
    for key, value in profile_data.items():
        setattr(profile, key, value)
    profile.full_clean()
    profile.save()
    if company is not None and company_data:
        for key, value in company_data.items():
            setattr(company, key, value)
        company.full_clean()
        company.save()
    return profile
