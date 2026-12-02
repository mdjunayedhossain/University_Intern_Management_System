"""Meeting requests, scheduling and calendar events (STU-UR5, USV-UR5, STU-SR9.2)."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.profiles.access import can_view_student
from apps.profiles.models import StudentProfile

from .links import create_link
from .models import CalendarEvent, Meeting, MeetingRequest

M = Meeting.Status
R = MeetingRequest.Status


def supervisors_of(student):
    """University and company supervisors a student may ask for a meeting."""
    users = []
    assignment = student.supervisor_assignments.filter(is_active=True)\
        .select_related('university_supervisor__user', 'company_supervisor__user').first()
    if assignment:
        users.append(assignment.university_supervisor.user)
        if assignment.company_supervisor:
            users.append(assignment.company_supervisor.user)
    return users


def is_supervisor_of(user, student):
    return (user.is_university_supervisor or user.is_company_supervisor) and can_view_student(user, student)


@transaction.atomic
def request_meeting(*, actor, supervisor, reason, preferred_time=None):
    student = StudentProfile.objects.get(user=actor)
    if supervisor not in supervisors_of(student):
        raise ValidationError({'supervisor': 'You can only ask your own supervisors for a meeting.'})
    if preferred_time and preferred_time < timezone.now():
        raise ValidationError({'preferred_time': 'The preferred time must be in the future.'})
    req = MeetingRequest.objects.create(student=student, supervisor=supervisor, reason=reason, preferred_time=preferred_time)
    notify(supervisor, Notification.EventType.MEETING, 'Meeting request',
           f'{actor.get_full_name()} asked for a meeting: {reason[:140]}', reverse('meetings:meeting_list'))
    return req


def _sync_events(meeting):
    """One calendar event per participant (student + organizer)."""
    end = meeting.scheduled_at + timedelta(minutes=meeting.duration_minutes)
    for owner in (meeting.student.user, meeting.organizer):
        CalendarEvent.objects.update_or_create(
            meeting=meeting, owner=owner,
            defaults={'title': meeting.title, 'event_type': CalendarEvent.EventType.MEETING,
                      'start_at': meeting.scheduled_at, 'end_at': end},
        )


def _notify_fixed(meeting, rescheduled=False):
    when = timezone.localtime(meeting.scheduled_at)
    notify(meeting.student.user, Notification.EventType.MEETING,
           'Meeting time changed' if rescheduled else 'Meeting fixed',
           f'{meeting.organizer.get_full_name()} set "{meeting.title}" for {when:%d %b %Y, %H:%M} '
           f'on {meeting.get_platform_display()}. Please accept the time or ask for a new one.',
           reverse('meetings:meeting_detail', args=[meeting.pk]))  # STU-SR9.2


@transaction.atomic
def schedule_meeting(*, actor, student, title, scheduled_at, platform, join_link, duration_minutes=30, agenda='',
                     meeting_request=None):
    """Supervisor fixes a meeting (from a request or directly) with a Zoom/Meet link (USV-SR5.1, STU-SR5.2)."""
    if not is_supervisor_of(actor, student):
        raise ValidationError('You can only schedule meetings with your own students.')
    if scheduled_at <= timezone.now():
        raise ValidationError({'scheduled_at': 'Choose a time in the future.'})
    if meeting_request is not None:
        meeting_request = MeetingRequest.objects.select_for_update().get(pk=meeting_request.pk)
        if meeting_request.supervisor_id != actor.pk or meeting_request.status != R.PENDING:
            raise ValidationError('This meeting request is no longer pending.')
    link = create_link(platform, join_link)
    meeting = Meeting(request=meeting_request, organizer=actor, student=student, title=title, agenda=agenda,
                      platform=platform, join_link=link, scheduled_at=scheduled_at, duration_minutes=duration_minutes,
                      status=M.PROPOSED)
    meeting.full_clean()
    meeting.save()
    if meeting_request is not None:
        meeting_request.status = R.SCHEDULED
        meeting_request.save(update_fields=['status'])
    _sync_events(meeting)
    _notify_fixed(meeting)
    return meeting


@transaction.atomic
def decline_request(*, actor, meeting_request, note=''):
    meeting_request = MeetingRequest.objects.select_for_update().get(pk=meeting_request.pk)
    if meeting_request.supervisor_id != actor.pk or meeting_request.status != R.PENDING:
        raise ValidationError('This meeting request is no longer pending.')
    meeting_request.status = R.DECLINED
    meeting_request.save(update_fields=['status'])
    notify(meeting_request.student.user, Notification.EventType.MEETING, 'Meeting request declined',
           f'{actor.get_full_name()} declined your meeting request.' + (f' Note: {note}' if note else ''),
           reverse('meetings:meeting_list'))
    return meeting_request


@transaction.atomic
def cancel_request(*, actor, meeting_request):
    meeting_request = MeetingRequest.objects.select_for_update().get(pk=meeting_request.pk)
    if meeting_request.student.user_id != actor.pk or meeting_request.status != R.PENDING:
        raise ValidationError('This meeting request can no longer be cancelled.')
    meeting_request.status = R.CANCELLED
    meeting_request.save(update_fields=['status'])
    return meeting_request


# Student responses (STU-SR5.3) ---------------------------------------------------------------------------------

@transaction.atomic
def respond(*, actor, meeting, accept, note=''):
    meeting = Meeting.objects.select_for_update().select_related('student__user', 'organizer').get(pk=meeting.pk)
    if meeting.student.user_id != actor.pk:
        raise ValidationError('This is not your meeting.')
    if meeting.status != M.PROPOSED:
        raise ValidationError('This meeting is not waiting for your answer.')
    if accept:
        meeting.status = M.CONFIRMED
        meeting.student_note = ''
        title, message = 'Meeting confirmed', f'{actor.get_full_name()} accepted "{meeting.title}".'
    else:
        if not note.strip():
            raise ValidationError({'note': 'Tell your supervisor which times suit you.'})
        meeting.status = M.RESCHEDULE_REQUESTED
        meeting.student_note = note.strip()
        title, message = 'New meeting time requested', f'{actor.get_full_name()} asked for a new time: {note.strip()}'
    meeting.save(update_fields=['status', 'student_note'])
    notify(meeting.organizer, Notification.EventType.MEETING, title, message,
           reverse('meetings:meeting_detail', args=[meeting.pk]), send_email=not accept)
    return meeting


# Organizer actions -----------------------------------------------------------------------------------------------

@transaction.atomic
def reschedule(*, actor, meeting, scheduled_at, join_link=None, platform=None):
    meeting = Meeting.objects.select_for_update().get(pk=meeting.pk)
    if meeting.organizer_id != actor.pk:
        raise ValidationError('Only the organizer can change this meeting.')
    if meeting.status not in (M.PROPOSED, M.RESCHEDULE_REQUESTED, M.CONFIRMED):
        raise ValidationError('This meeting can no longer be changed.')
    if scheduled_at <= timezone.now():
        raise ValidationError({'scheduled_at': 'Choose a time in the future.'})
    if platform:
        meeting.platform = platform
    if join_link:
        meeting.join_link = create_link(meeting.platform, join_link)
    meeting.scheduled_at = scheduled_at
    meeting.status = M.PROPOSED
    meeting.save()
    _sync_events(meeting)
    _notify_fixed(meeting, rescheduled=True)
    return meeting


@transaction.atomic
def close_meeting(*, actor, meeting, status):
    """Organizer marks COMPLETED (after a confirmed meeting) or CANCELLED."""
    meeting = Meeting.objects.select_for_update().get(pk=meeting.pk)
    if meeting.organizer_id != actor.pk:
        raise ValidationError('Only the organizer can change this meeting.')
    allowed = {M.COMPLETED: {M.CONFIRMED}, M.CANCELLED: {M.PROPOSED, M.RESCHEDULE_REQUESTED, M.CONFIRMED}}
    if meeting.status not in allowed.get(status, set()):
        raise ValidationError(f'A {meeting.get_status_display().lower()} meeting cannot be marked {status.lower()}.')
    meeting.status = status
    meeting.save(update_fields=['status'])
    if status == M.CANCELLED:
        meeting.calendar_events.all().delete()
        notify(meeting.student.user, Notification.EventType.MEETING, 'Meeting cancelled',
               f'"{meeting.title}" on {timezone.localtime(meeting.scheduled_at):%d %b %Y, %H:%M} was cancelled.',
               reverse('meetings:meeting_detail', args=[meeting.pk]))
    return meeting
