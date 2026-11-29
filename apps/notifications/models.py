from django.conf import settings
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """Dashboard notification, optionally also sent by email (NF8: within one minute)."""

    class EventType(models.TextChoices):
        ACCOUNT = 'ACCOUNT', 'Account'
        COMPANY_ACCESS = 'COMPANY_ACCESS', 'Company access'
        APPLICATION = 'APPLICATION', 'Application'
        PROPOSAL = 'PROPOSAL', 'Proposal'
        TASK = 'TASK', 'Task'
        MEETING = 'MEETING', 'Meeting'
        EXTENSION = 'EXTENSION', 'Extension'
        EVALUATION = 'EVALUATION', 'Evaluation'
        ANNOUNCEMENT = 'ANNOUNCEMENT', 'Announcement'
        SYSTEM = 'SYSTEM', 'System'

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    event_type = models.CharField(max_length=20, choices=EventType.choices, default=EventType.SYSTEM)
    title = models.CharField(max_length=200)
    message = models.TextField()
    link = models.CharField(max_length=255, blank=True, help_text='Page to open when the notification is clicked.')
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    send_email = models.BooleanField(default=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['recipient', 'is_read'])]

    def __str__(self):
        return f'{self.title} -> {self.recipient}'

    def mark_read(self):
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])
