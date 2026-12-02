from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from apps.core.validators import validate_file_size

SUBMISSION_EXTENSIONS = ['pdf', 'doc', 'docx', 'txt', 'zip', 'png', 'jpg', 'jpeg', 'ppt', 'pptx', 'xlsx', 'csv']


class Task(models.Model):
    """A task assigned by the university supervisor to a student's placement (USV-SR3.1)."""

    placement = models.ForeignKey('internships.Placement', on_delete=models.CASCADE, related_name='tasks')
    assigned_by = models.ForeignKey(
        'profiles.UniversitySupervisorProfile', on_delete=models.SET_NULL, null=True, related_name='tasks_assigned'
    )
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    deadline = models.DateTimeField()
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-deadline']

    def __str__(self):
        return self.title


class TaskSubmission(models.Model):
    """
    Work submitted by a student. Linked to an assigned task, or left without a task
    for a daily work log (STU-SR4.1).
    """

    placement = models.ForeignKey('internships.Placement', on_delete=models.CASCADE, related_name='submissions')
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name='submissions')
    description = models.TextField()
    file = models.FileField(
        upload_to='task_submissions/%Y/', blank=True,
        validators=[FileExtensionValidator(SUBMISSION_EXTENSIONS), validate_file_size],
    )
    submitted_at = models.DateTimeField(default=timezone.now)
    is_late = models.BooleanField(default=False)  # BR3

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        label = self.task.title if self.task_id else 'Daily log'
        return f'{label} - {self.placement.student}'

    def clean(self):
        if self.task_id and self.placement_id and self.task.placement_id != self.placement_id:
            raise ValidationError('The task does not belong to this placement.')

    def save(self, *args, **kwargs):
        self.is_late = bool(self.task_id and self.submitted_at > self.task.deadline)
        super().save(*args, **kwargs)


class TaskReview(models.Model):
    class ReviewerKind(models.TextChoices):
        UNIVERSITY = 'UNIVERSITY', 'University Supervisor'
        COMPANY = 'COMPANY', 'Company Supervisor'

    class Rating(models.TextChoices):
        GOOD = 'GOOD', 'Good'
        SATISFACTORY = 'SATISFACTORY', 'Satisfactory'
        BAD = 'BAD', 'Bad'

    submission = models.ForeignKey(TaskSubmission, on_delete=models.CASCADE, related_name='reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='task_reviews')
    reviewer_kind = models.CharField(max_length=12, choices=ReviewerKind.choices)
    rating = models.CharField(max_length=12, choices=Rating.choices, blank=True)
    comments = models.TextField(blank=True)
    comments_ai_assisted = models.BooleanField(default=False, help_text='Comment was drafted with AI (NF4).')
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-reviewed_at']
        constraints = [
            models.UniqueConstraint(fields=['submission', 'reviewer'], name='one_review_per_reviewer'),
        ]

    def __str__(self):
        return f'{self.get_reviewer_kind_display()} review of {self.submission}'
