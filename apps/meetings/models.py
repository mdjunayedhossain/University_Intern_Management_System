from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class MeetingRequest(models.Model):
    """A student asks a supervisor for a meeting (STU-SR5.1)."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        DECLINED = 'DECLINED', 'Declined'
        CANCELLED = 'CANCELLED', 'Cancelled'

    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.CASCADE, related_name='meeting_requests')
    supervisor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='meeting_requests_received',
        help_text='University or company supervisor the request is sent to.',
    )
    reason = models.TextField()
    preferred_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-requested_at']

    def __str__(self):
        return f'{self.student} -> {self.supervisor}'


class Meeting(models.Model):
    class Platform(models.TextChoices):
        ZOOM = 'ZOOM', 'Zoom'
        GOOGLE_MEET = 'GOOGLE_MEET', 'Google Meet'

    class Status(models.TextChoices):
        PROPOSED = 'PROPOSED', 'Proposed'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        RESCHEDULE_REQUESTED = 'RESCHEDULE_REQUESTED', 'New time requested'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    request = models.OneToOneField(
        MeetingRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='meeting',
        help_text='Empty when the supervisor schedules the meeting directly.',
    )
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='meetings_organized')
    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.CASCADE, related_name='meetings')
    title = models.CharField(max_length=200)
    agenda = models.TextField(blank=True)
    platform = models.CharField(max_length=15, choices=Platform.choices, default=Platform.GOOGLE_MEET)
    join_link = models.URLField(blank=True)
    scheduled_at = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PROPOSED)
    student_note = models.TextField(blank=True, help_text='Student reason when asking for a new time.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-scheduled_at']

    def __str__(self):
        return f'{self.title} ({self.scheduled_at:%Y-%m-%d %H:%M})'


class CalendarEvent(models.Model):
    class EventType(models.TextChoices):
        MEETING = 'MEETING', 'Meeting'
        DEADLINE = 'DEADLINE', 'Deadline'
        OTHER = 'OTHER', 'Other'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='calendar_events')
    title = models.CharField(max_length=200)
    event_type = models.CharField(max_length=10, choices=EventType.choices, default=EventType.OTHER)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(null=True, blank=True)
    meeting = models.ForeignKey(
        Meeting, on_delete=models.CASCADE, null=True, blank=True, related_name='calendar_events'
    )
    task = models.ForeignKey(
        'tasks.Task', on_delete=models.CASCADE, null=True, blank=True, related_name='calendar_events'
    )

    class Meta:
        ordering = ['start_at']

    def __str__(self):
        return self.title

    def clean(self):
        if self.end_at and self.start_at and self.end_at < self.start_at:
            raise ValidationError({'end_at': 'End time cannot be before the start time.'})
