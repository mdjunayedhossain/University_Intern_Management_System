from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class ExtensionRequest(models.Model):
    """
    BR4: needs the opinion of the university supervisor and the company supervisor,
    and the final approval of the admin.
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    placement = models.ForeignKey('internships.Placement', on_delete=models.CASCADE, related_name='extension_requests')
    reason = models.TextField()
    current_end_date = models.DateField()
    new_end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-requested_at']

    def __str__(self):
        return f'Extension for {self.placement} to {self.new_end_date}'

    def clean(self):
        if self.current_end_date and self.new_end_date and self.new_end_date <= self.current_end_date:
            raise ValidationError({'new_end_date': 'New end date must be after the current end date.'})


class ExtensionOpinion(models.Model):
    class GivenByRole(models.TextChoices):
        UNIVERSITY = 'UNIVERSITY', 'University Supervisor'
        COMPANY = 'COMPANY', 'Company Supervisor'

    class Opinion(models.TextChoices):
        RECOMMEND = 'RECOMMEND', 'Recommend'
        NOT_RECOMMEND = 'NOT_RECOMMEND', 'Do not recommend'

    request = models.ForeignKey(ExtensionRequest, on_delete=models.CASCADE, related_name='opinions')
    given_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='extension_opinions')
    given_by_role = models.CharField(max_length=12, choices=GivenByRole.choices)
    opinion = models.CharField(max_length=15, choices=Opinion.choices)
    comments = models.TextField(blank=True)
    given_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['given_at']
        constraints = [
            models.UniqueConstraint(fields=['request', 'given_by_role'], name='one_opinion_per_role'),
        ]

    def __str__(self):
        return f'{self.get_given_by_role_display()}: {self.get_opinion_display()}'


class ExtensionDecision(models.Model):
    class Decision(models.TextChoices):
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    request = models.OneToOneField(ExtensionRequest, on_delete=models.CASCADE, related_name='decision')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='extension_decisions')
    decision = models.CharField(max_length=10, choices=Decision.choices)
    remarks = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-decided_at']

    def __str__(self):
        return f'{self.get_decision_display()} - {self.request}'
