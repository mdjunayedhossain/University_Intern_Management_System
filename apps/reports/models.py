from django.conf import settings
from django.db import models


class Report(models.Model):
    class ReportType(models.TextChoices):
        ACTIVE_INTERNS = 'ACTIVE_INTERNS', 'Active interns'
        COMPLETED_INTERNSHIPS = 'COMPLETED_INTERNSHIPS', 'Completed internships'
        SUPERVISOR_WORKLOAD = 'SUPERVISOR_WORKLOAD', 'Supervisor workload'
        GRADES = 'GRADES', 'Grades'

    class FileFormat(models.TextChoices):
        PDF = 'PDF', 'PDF'
        EXCEL = 'EXCEL', 'Excel'

    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reports'
    )
    report_type = models.CharField(max_length=25, choices=ReportType.choices)
    file_format = models.CharField(max_length=5, choices=FileFormat.choices)
    parameters = models.JSONField(default=dict, blank=True)
    file = models.FileField(upload_to='reports/%Y/', blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-generated_at']

    def __str__(self):
        return f'{self.get_report_type_display()} ({self.file_format})'


def action_label(code):
    words = (code or '').replace('_', ' ').strip().lower()
    return (words[:1].upper() + words[1:]).replace(' ai ', ' AI ') if words else ''


class AuditEvent(models.Model):
    """
    Record of a key action (ADM-SR7.1, NF7). Audit events can be created
    but never changed or deleted through the application.
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='audit_events'
    )
    action = models.CharField(max_length=100, help_text='e.g. ACCOUNT_APPROVED, MARKS_CHANGED')
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=50, blank=True)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['object_type', 'object_id']), models.Index(fields=['action'])]

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.object_type}#{self.object_id}'

    @property
    def action_label(self):
        """Readable form of the action code: ACCOUNT_APPROVED -> 'Account approved'."""
        return action_label(self.action)

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise PermissionError('Audit events cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError('Audit events cannot be deleted.')


class BackupJob(models.Model):
    class Status(models.TextChoices):
        RUNNING = 'RUNNING', 'Running'
        SUCCESS = 'SUCCESS', 'Success'
        FAILED = 'FAILED', 'Failed'

    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='backup_jobs', help_text='Empty for automatic daily backups.',
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    storage_path = models.CharField(max_length=500, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f'Backup {self.started_at:%Y-%m-%d %H:%M} ({self.status})'

    @property
    def file_name(self):
        return self.storage_path.replace('\\', '/').rsplit('/', 1)[-1]
