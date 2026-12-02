from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.validators import validate_file_size

DOCUMENT_EXTENSIONS = ['pdf', 'doc', 'docx']


class StudentProfile(models.Model):
    class Status(models.TextChoices):  # BR9
        PENDING = 'PENDING', 'Pending'
        ACTIVE = 'ACTIVE', 'Active'
        ON_HOLD = 'ON_HOLD', 'On-hold'
        COMPLETED = 'COMPLETED', 'Completed'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='student_profile')
    student_id = models.CharField('student ID', max_length=30, unique=True)
    department = models.ForeignKey('accounts.Department', on_delete=models.PROTECT, related_name='students')
    batch = models.CharField(max_length=20, blank=True)
    cgpa = models.DecimalField(
        'CGPA', max_digits=3, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('4.00'))],
    )
    skills = models.TextField(blank=True, help_text='Comma-separated list of skills.')
    projects = models.TextField(blank=True)
    cv_file = models.FileField(
        'CV', upload_to='cvs/%Y/', blank=True,
        validators=[FileExtensionValidator(DOCUMENT_EXTENSIONS), validate_file_size],
    )
    public_profile_opt_in = models.BooleanField(
        default=False, help_text='Allow contact details and CGPA on the public intern page (NF11).'
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['student_id']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cgpa__isnull=True) | models.Q(cgpa__gte=0, cgpa__lte=4),
                name='student_cgpa_range',
            ),
        ]

    def __str__(self):
        return f'{self.user} ({self.student_id})'


class UniversitySupervisorProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='university_supervisor_profile'
    )
    department = models.ForeignKey('accounts.Department', on_delete=models.PROTECT, related_name='supervisors')
    designation = models.CharField(max_length=80, blank=True, help_text='e.g. Lecturer, Assistant Professor')
    max_students = models.PositiveSmallIntegerField(default=10, validators=[MinValueValidator(1)])  # BR8

    class Meta:
        ordering = ['user__first_name', 'user__last_name']
        constraints = [
            models.CheckConstraint(condition=models.Q(max_students__gte=1), name='supervisor_max_students_min_1'),
        ]

    def __str__(self):
        return str(self.user)

    @property
    def active_student_count(self):
        return self.assignments.filter(is_active=True).count()

    @property
    def has_reached_limit(self):
        return self.active_student_count >= self.max_students


class Company(models.Model):
    """A company that offers internships. Gets access only after admin approval (BR1)."""

    class AccessStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    name = models.CharField(max_length=150, unique=True)
    industry = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=255, blank=True)
    website = models.URLField(blank=True)
    description = models.TextField(blank=True)
    access_status = models.CharField(max_length=20, choices=AccessStatus.choices, default=AccessStatus.PENDING)
    access_requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='companies_reviewed',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'companies'

    def __str__(self):
        return self.name


class CompanySupervisorProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='company_supervisor_profile'
    )
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='supervisors')
    designation = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ['company__name']

    def __str__(self):
        return f'{self.user} - {self.company}'


class SupervisorAssignment(models.Model):
    """Admin assigns a student to a university supervisor and a company supervisor (ADM-FR5)."""

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name='supervisor_assignments')
    university_supervisor = models.ForeignKey(
        UniversitySupervisorProfile, on_delete=models.PROTECT, related_name='assignments'
    )
    company_supervisor = models.ForeignKey(
        CompanySupervisorProfile, on_delete=models.PROTECT, null=True, blank=True, related_name='assignments'
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assignments_made'
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-assigned_at']

    def __str__(self):
        return f'{self.student} -> {self.university_supervisor}'

    def clean(self):
        if not self.is_active or not self.university_supervisor_id:
            return
        others = SupervisorAssignment.objects.filter(is_active=True)
        if self.pk:
            others = others.exclude(pk=self.pk)
        if self.student_id and others.filter(student_id=self.student_id).exists():
            raise ValidationError('This student already has an active supervisor assignment.')
        supervisor = self.university_supervisor
        if others.filter(university_supervisor=supervisor).count() >= supervisor.max_students:
            raise ValidationError(
                f'{supervisor} has reached the maximum of {supervisor.max_students} students.'
            )
