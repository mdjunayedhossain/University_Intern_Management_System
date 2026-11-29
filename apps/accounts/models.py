from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class Department(models.Model):
    """An academic department, e.g. Computer Science and Engineering (CSE)."""

    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.code})'


class UIMSUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # A superuser is always an approved University Admin.
        extra_fields.setdefault('role', User.Role.ADMIN)
        extra_fields.setdefault('approval_status', User.ApprovalStatus.APPROVED)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """
    A person who can log in to UIMS. Every user has exactly one role.
    Accounts stay pending until a University Admin approves them (BR1).
    """

    class Role(models.TextChoices):
        STUDENT = 'STUDENT', 'Student'
        UNIVERSITY_SUPERVISOR = 'UNIVERSITY_SUPERVISOR', 'University Supervisor'
        COMPANY_SUPERVISOR = 'COMPANY_SUPERVISOR', 'Company Supervisor'
        ADMIN = 'ADMIN', 'University Admin'

    class ApprovalStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'
        SUSPENDED = 'SUSPENDED', 'Suspended'

    email = models.EmailField('email address', unique=True)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=30, choices=Role.choices, default=Role.STUDENT)
    approval_status = models.CharField(
        max_length=20, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING
    )
    approved_by = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_users'
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    REQUIRED_FIELDS = ['email']

    objects = UIMSUserManager()

    class Meta:
        ordering = ['username']

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_approved(self):
        return self.approval_status == self.ApprovalStatus.APPROVED

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_university_supervisor(self):
        return self.role == self.Role.UNIVERSITY_SUPERVISOR

    @property
    def is_company_supervisor(self):
        return self.role == self.Role.COMPANY_SUPERVISOR

    @property
    def is_uims_admin(self):
        return self.role == self.Role.ADMIN
