"""Internship posts, applications, selection and placements (STU-UR3, CSV-UR2, BR2, BR9, Q24, Q30)."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core.ai import match_score
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.profiles.access import company_of, is_assigned_university_supervisor
from apps.profiles.models import StudentProfile
from apps.reports.services import record_audit

from .models import Application, Internship, Placement

A = Application.Status
I = Internship.Status  # noqa: E741
P = Placement.Status


def _require_company_supervisor(actor, internship=None):
    company = company_of(actor) if actor.is_company_supervisor else None
    if company is None or company.access_status != 'APPROVED':
        raise ValidationError('Only supervisors of an approved company can manage internship posts.')
    if internship is not None and internship.company_id != company.pk:
        raise ValidationError('This internship belongs to another company.')
    return company


# --- Posts (CSV-SR1.4, CSV-FR3) ---------------------------------------------------------------------------------------

INTERNSHIP_TRANSITIONS = {I.DRAFT: {I.OPEN}, I.OPEN: {I.CLOSED, I.DRAFT}, I.CLOSED: set()}


@transaction.atomic
def save_internship(*, actor, internship):
    """Create or update a post for the actor's company. New posts start as Draft."""
    company = _require_company_supervisor(actor)
    if internship.pk:
        stored = Internship.objects.select_for_update().get(pk=internship.pk)
        if stored.company_id != company.pk:
            raise ValidationError('This internship belongs to another company.')
        if stored.status == I.CLOSED:
            raise ValidationError('A closed internship cannot be edited.')
        internship.status = stored.status
    else:
        internship.company = company
        internship.posted_by = actor.company_supervisor_profile
        internship.status = I.DRAFT
    internship.full_clean()
    internship.save()
    return internship


@transaction.atomic
def change_internship_status(*, actor, internship, status):
    internship = Internship.objects.select_for_update().get(pk=internship.pk)
    _require_company_supervisor(actor, internship)
    if status not in INTERNSHIP_TRANSITIONS.get(internship.status, set()):
        raise ValidationError(f'A {internship.get_status_display().lower()} post cannot be changed to '
                              f'{Internship.Status(status).label.lower()}.')
    if internship.status == I.OPEN and status == I.DRAFT and internship.applications.exists():
        raise ValidationError('This post already has applications, so it cannot go back to draft. Close it instead.')
    internship.status = status
    internship.save(update_fields=['status', 'updated_at'])
    return internship


# --- Applications (STU-SR3.3–3.5, STU-FR7–FR8) --------------------------------------------------------------------------

def ongoing_placement(student):
    return student.placements.filter(status__in=Placement.ONGOING).first()


def apply_block_reason(student, internship):
    """Why ``student`` cannot apply now, or None (DESIGN §3.4 Apply button state)."""
    if internship.status != I.OPEN or internship.company.access_status != 'APPROVED':
        return 'This internship is not open for applications.'
    if internship.application_deadline and internship.application_deadline < timezone.localdate():
        return 'The application deadline has passed.'
    if ongoing_placement(student):
        return 'You are already enrolled in an internship (one internship at a time).'  # BR2
    if student.applications.filter(internship=internship).exists():
        return 'You have already applied for this internship.'
    return None


@transaction.atomic
def apply(*, actor, internship):
    student = StudentProfile.objects.select_for_update().get(user=actor)
    internship = Internship.objects.select_related('company').get(pk=internship.pk)
    reason = apply_block_reason(student, internship)
    if reason:
        raise ValidationError(reason)
    try:
        with transaction.atomic():
            application = Application.objects.create(student=student, internship=internship, status=A.APPLIED,
                                                     match_score=match_score(student, internship))
    except IntegrityError:
        raise ValidationError('You have already applied for this internship.')
    recipients = [s.user for s in internship.company.supervisors.select_related('user')]
    notify_many(recipients, Notification.EventType.APPLICATION, 'New applicant',
                f'{student.user.get_full_name()} applied for {internship.title}.',
                reverse('internships:company_applicants') + f'?internship={internship.pk}', send_email=False)
    return application


@transaction.atomic
def withdraw_application(*, actor, application):
    application = Application.objects.select_for_update().select_related('student').get(pk=application.pk)
    if application.student.user_id != actor.pk:
        raise ValidationError('You can only cancel your own applications.')
    if application.status not in (A.APPLIED, A.SHORTLISTED):
        raise ValidationError(f'An application that is {application.get_status_display().lower()} cannot be cancelled.')
    application.status = A.WITHDRAWN
    application.save(update_fields=['status', 'updated_at'])
    return application


APPLICATION_TRANSITIONS = {
    'shortlist': ({A.APPLIED}, A.SHORTLISTED),
    'reject': ({A.APPLIED, A.SHORTLISTED}, A.REJECTED),
    'select': ({A.SHORTLISTED}, A.SELECTED),
}


def placement_dates(internship):
    start = timezone.localdate()
    if internship.semester_id and internship.semester.start_date > start:
        start = internship.semester.start_date
    return start, start + timedelta(weeks=internship.duration_weeks)


@transaction.atomic
def decide_application(*, actor, application, action, request=None):
    """Shortlist / reject / select (CSV-SR2.4, CSV-FR7). Select creates the placement (BR2, Q24, Q30)."""
    if action not in APPLICATION_TRANSITIONS:
        raise ValidationError('Unknown action.')
    application = Application.objects.select_for_update().select_related('internship__company', 'student__user')\
        .get(pk=application.pk)
    _require_company_supervisor(actor, application.internship)
    allowed, target = APPLICATION_TRANSITIONS[action]
    if application.status not in allowed:
        raise ValidationError(f'An application that is {application.get_status_display().lower()} cannot be '
                              f'{"selected" if action == "select" else action + "ed"}.')
    student = application.student
    placement = None
    if target == A.SELECTED:
        internship = Internship.objects.select_for_update().get(pk=application.internship_id)
        StudentProfile.objects.select_for_update().get(pk=student.pk)
        if internship.applications.filter(status=A.SELECTED).count() >= internship.slots:  # Q30
            raise ValidationError(f'All {internship.slots} place{"s" if internship.slots != 1 else ""} for this '
                                  f'internship are already filled.')
        if ongoing_placement(student):  # BR2
            raise ValidationError('This student is already enrolled in another internship.')
        application.status = A.SELECTED
        application.save(update_fields=['status', 'updated_at'])
        start, end = placement_dates(internship)
        placement = Placement(application=application, student=student, internship=internship,
                              start_date=start, end_date=end, status=P.ACTIVE)
        placement.full_clean()
        placement.save()
        student.status = StudentProfile.Status.ACTIVE  # BR9
        student.save(update_fields=['status', 'updated_at'])
        record_audit(actor, 'STUDENT_SELECTED', placement, new={'application': application.pk,
                                                                 'internship': internship.pk}, request=request)
        # Q24: other open applications are withdrawn automatically.
        others = student.applications.filter(status__in=[A.APPLIED, A.SHORTLISTED]).exclude(pk=application.pk)\
            .select_related('internship')
        for other in others:
            other.status = A.WITHDRAWN
            other.save(update_fields=['status', 'updated_at'])
        notify(student.user, Notification.EventType.APPLICATION, 'You were selected',
               f'{internship.company.name} selected you for {internship.title}. Your internship starts on '
               f'{start:%d %b %Y}. Other open applications were withdrawn.', reverse('core:dashboard'))
    else:
        application.status = target
        application.save(update_fields=['status', 'updated_at'])
        notify(student.user, Notification.EventType.APPLICATION,
               f'Application {application.get_status_display().lower()}',
               f'Your application for {application.internship.title} at {application.internship.company.name} '
               f'is now {application.get_status_display().lower()}.', reverse('internships:my_applications'),
               send_email=target == A.REJECTED)
    return placement or application


# --- Placement status (BR9, Q16) ---------------------------------------------------------------------------------------

PLACEMENT_TRANSITIONS = {P.ACTIVE: {P.ON_HOLD, P.TERMINATED}, P.ON_HOLD: {P.ACTIVE, P.TERMINATED}}
STUDENT_STATUS_FOR = {P.ACTIVE: StudentProfile.Status.ACTIVE, P.ON_HOLD: StudentProfile.Status.ON_HOLD,
                      P.TERMINATED: StudentProfile.Status.PENDING}


@transaction.atomic
def change_placement_status(*, actor, placement, status, reason='', request=None):
    """Admin or the assigned university supervisor puts a placement on hold / back to active; admin terminates."""
    placement = Placement.objects.select_for_update().select_related('student__user').get(pk=placement.pk)
    is_supervisor = actor.is_university_supervisor and is_assigned_university_supervisor(actor, placement.student)
    if not (actor.is_uims_admin or (is_supervisor and status != P.TERMINATED)):
        raise ValidationError('You cannot change the status of this placement.')
    if status not in PLACEMENT_TRANSITIONS.get(placement.status, set()):
        raise ValidationError(f'A {placement.get_status_display().lower()} placement cannot be changed to '
                              f'{Placement.Status(status).label.lower()}.')
    if status in (P.ON_HOLD, P.TERMINATED) and not reason.strip():
        raise ValidationError('Please give a reason.')
    old = placement.status
    placement.status = status
    placement.save(update_fields=['status'])
    student = placement.student
    student.status = STUDENT_STATUS_FOR[status]
    student.save(update_fields=['status', 'updated_at'])
    record_audit(actor, 'PLACEMENT_STATUS_CHANGED', placement, old={'status': old},
                 new={'status': status, 'reason': reason}, request=request)
    notify(student.user, Notification.EventType.SYSTEM, f'Internship status: {placement.get_status_display()}',
           f'Your internship status changed to {placement.get_status_display().lower()}.'
           + (f' Reason: {reason}' if reason else ''), reverse('core:dashboard'))
    return placement
