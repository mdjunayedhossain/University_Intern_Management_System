from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models

from apps.core.validators import validate_file_size


class ProjectProposal(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        REVISION = 'REVISION', 'Needs revision'

    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.CASCADE, related_name='proposals')
    placement = models.ForeignKey(
        'internships.Placement', on_delete=models.SET_NULL, null=True, blank=True, related_name='proposals'
    )
    previous_version = models.OneToOneField(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='next_version'
    )
    version = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=200)
    description = models.TextField()
    file = models.FileField(
        upload_to='proposals/%Y/', blank=True,
        validators=[FileExtensionValidator(['pdf', 'doc', 'docx']), validate_file_size],
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        return f'{self.title} (v{self.version})'


class ProposalReview(models.Model):
    class Decision(models.TextChoices):
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        REVISION = 'REVISION', 'Revision requested'

    proposal = models.ForeignKey(ProjectProposal, on_delete=models.CASCADE, related_name='reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='proposal_reviews')
    decision = models.CharField(max_length=10, choices=Decision.choices)
    comments = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-reviewed_at']

    def __str__(self):
        return f'{self.get_decision_display()} - {self.proposal}'
