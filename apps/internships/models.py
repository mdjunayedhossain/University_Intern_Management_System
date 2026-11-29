from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Internship(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        OPEN = 'OPEN', 'Open'
        CLOSED = 'CLOSED', 'Closed'

    company = models.ForeignKey('profiles.Company', on_delete=models.CASCADE, related_name='internships')
    posted_by = models.ForeignKey(
        'profiles.CompanySupervisorProfile', on_delete=models.SET_NULL, null=True, related_name='internships'
    )
    semester = models.ForeignKey(
        'core.Semester', on_delete=models.SET_NULL, null=True, blank=True, related_name='internships'
    )
    title = models.CharField(max_length=200)
    description = models.TextField()
    requirements = models.TextField()
    field = models.CharField(max_length=100, help_text='e.g. Web Development, Data Science')
    location = models.CharField(max_length=150)
    duration_weeks = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    slots = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    application_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    text_ai_assisted = models.BooleanField(default=False, help_text='Post text was drafted with AI (NF4).')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.title} @ {self.company}'


class Application(models.Model):
    class Status(models.TextChoices):
        APPLIED = 'APPLIED', 'Applied'
        SHORTLISTED = 'SHORTLISTED', 'Shortlisted'
        SELECTED = 'SELECTED', 'Selected'
        REJECTED = 'REJECTED', 'Rejected'
        WITHDRAWN = 'WITHDRAWN', 'Withdrawn'

    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.CASCADE, related_name='applications')
    internship = models.ForeignKey(Internship, on_delete=models.CASCADE, related_name='applications')
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.APPLIED)
    match_score = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text='AI match score from 0 to 100.',
    )
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-applied_at']
        constraints = [
            models.UniqueConstraint(fields=['student', 'internship'], name='unique_application_per_internship'),
        ]

    def __str__(self):
        return f'{self.student} -> {self.internship}'


class Placement(models.Model):
    """Created when a student is selected for an internship. Central record for tasks, grades, etc."""

    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        ON_HOLD = 'ON_HOLD', 'On-hold'
        COMPLETED = 'COMPLETED', 'Completed'
        TERMINATED = 'TERMINATED', 'Terminated'

    ONGOING = (Status.ACTIVE, Status.ON_HOLD)

    application = models.OneToOneField(Application, on_delete=models.PROTECT, related_name='placement')
    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.PROTECT, related_name='placements')
    internship = models.ForeignKey(Internship, on_delete=models.PROTECT, related_name='placements')
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.ACTIVE)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date']

    def __str__(self):
        return f'{self.student} at {self.internship.company}'

    def clean(self):
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            raise ValidationError({'end_date': 'End date must be after the start date.'})
        if self.application_id:
            if self.application.status != Application.Status.SELECTED:
                raise ValidationError('A placement can only be created from a selected application.')
            if self.student_id and self.application.student_id != self.student_id:
                raise ValidationError('Placement student must match the application student.')
        # BR2: a student can be enrolled in only one internship at a time.
        if self.student_id and self.status in self.ONGOING:
            ongoing = Placement.objects.filter(student_id=self.student_id, status__in=self.ONGOING)
            if self.pk:
                ongoing = ongoing.exclude(pk=self.pk)
            if ongoing.exists():
                raise ValidationError('This student is already enrolled in another internship.')
