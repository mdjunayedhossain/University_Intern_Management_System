from datetime import date

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Semester(models.Model):
    """
    Internship semester set by the admin (ADM-SR4.1). The university runs three terms a year:
    Spring (Jan–Apr), Summer (May–Aug) and Fall (Sep–Dec). The name is built from term + year.
    """

    class Term(models.TextChoices):
        SPRING = 'SPRING', 'Spring'
        SUMMER = 'SUMMER', 'Summer'
        FALL = 'FALL', 'Fall'

    # Standard term dates (month, day) used to pre-fill new semesters; the admin can change them.
    TERM_DATES = {
        Term.SPRING: ((1, 1), (4, 30)),
        Term.SUMMER: ((5, 1), (8, 31)),
        Term.FALL: ((9, 1), (12, 31)),
    }
    TERM_ORDER = {Term.SPRING: 1, Term.SUMMER: 2, Term.FALL: 3}

    class LateRule(models.TextChoices):
        MARK_LATE = 'MARK_LATE', 'Accept and mark as late'
        REJECT = 'REJECT', 'Do not accept after deadline'

    term = models.CharField(max_length=10, choices=Term.choices, default=Term.SPRING)
    year = models.PositiveSmallIntegerField(validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    name = models.CharField(max_length=60, unique=True, editable=False, help_text='Built from term and year.')
    start_date = models.DateField()
    end_date = models.DateField()
    late_rule = models.CharField(max_length=20, choices=LateRule.choices, default=LateRule.MARK_LATE)
    is_current = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='semesters_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date']
        constraints = [models.UniqueConstraint(fields=['term', 'year'], name='unique_semester_term_year')]

    def __str__(self):
        return self.name

    @classmethod
    def term_for(cls, day):
        """The term a calendar date falls in: (term, year)."""
        if day.month <= 4:
            return cls.Term.SPRING, day.year
        if day.month <= 8:
            return cls.Term.SUMMER, day.year
        return cls.Term.FALL, day.year

    @classmethod
    def standard_dates(cls, term, year):
        (sm, sd), (em, ed) = cls.TERM_DATES[term]
        return date(year, sm, sd), date(year, em, ed)

    @classmethod
    def next_term(cls, term, year):
        order = [cls.Term.SPRING, cls.Term.SUMMER, cls.Term.FALL]
        i = order.index(term)
        return (order[i + 1], year) if i < 2 else (cls.Term.SPRING, year + 1)

    @classmethod
    def previous_term(cls, term, year):
        order = [cls.Term.SPRING, cls.Term.SUMMER, cls.Term.FALL]
        i = order.index(term)
        return (order[i - 1], year) if i > 0 else (cls.Term.FALL, year - 1)

    @property
    def timing(self):
        """'current', 'upcoming', 'running' (dates include today but not flagged current) or 'past'."""
        today = date.today()
        if self.is_current:
            return 'current'
        if self.start_date > today:
            return 'upcoming'
        if self.end_date < today:
            return 'past'
        return 'running'

    def clean(self):
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            raise ValidationError({'end_date': 'End date must be after the start date.'})
        if self.term and self.year:
            clash = Semester.objects.filter(term=self.term, year=self.year)
            if self.pk:
                clash = clash.exclude(pk=self.pk)
            if clash.exists():
                raise ValidationError({'term': f'{self.get_term_display()} {self.year} already exists.'})

    def save(self, *args, **kwargs):
        self.name = f'{self.get_term_display()} {self.year}'
        super().save(*args, **kwargs)


class Announcement(models.Model):
    class Audience(models.TextChoices):
        ALL = 'ALL', 'Everyone'
        STUDENTS = 'STUDENTS', 'Students'
        UNIVERSITY_SUPERVISORS = 'UNIVERSITY_SUPERVISORS', 'University Supervisors'
        COMPANY_SUPERVISORS = 'COMPANY_SUPERVISORS', 'Company Supervisors'

    title = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(max_length=30, choices=Audience.choices, default=Audience.ALL)
    is_published = models.BooleanField(default=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='announcements'
    )
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-published_at']

    def __str__(self):
        return self.title


class PublicInternStory(models.Model):
    """An intern's experience shown on the public intern page (STU-SR8.1, NF11)."""

    student = models.ForeignKey('profiles.StudentProfile', on_delete=models.CASCADE, related_name='stories')
    company = models.ForeignKey('profiles.Company', on_delete=models.CASCADE, related_name='intern_stories')
    title = models.CharField(max_length=200)
    experience_text = models.TextField()
    is_visible = models.BooleanField(default=False, help_text='Shown publicly only when the student allows it.')
    is_hidden_by_admin = models.BooleanField(default=False, help_text='Hidden from the public page by the admin.')
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-published_at', '-created_at']
        verbose_name_plural = 'public intern stories'

    def __str__(self):
        return self.title


class AISummary(models.Model):
    """
    Text generated by the AI service for any record (task submission, report, ...).
    Always shown with an 'AI generated' label (NF4).
    """

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    source = GenericForeignKey('content_type', 'object_id')

    summary_text = models.TextField()
    model_name = models.CharField(max_length=100, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='ai_summaries'
    )
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-generated_at']
        indexes = [models.Index(fields=['content_type', 'object_id'])]
        verbose_name = 'AI summary'
        verbose_name_plural = 'AI summaries'

    def __str__(self):
        return f'AI summary of {self.content_type.model} #{self.object_id}'


class SiteSettings(models.Model):
    """
    System settings the University Admin changes in the app (ADM-SR1.2: "manage system data, announcements
    and settings from one place"). One row (pk=1). Secrets (SMTP password, AI key, database) stay in .env.
    """

    university_name = models.CharField(max_length=150, default='East Valley University')
    system_name = models.CharField(max_length=40, default='UIMS', help_text='Short name shown in the menu and emails.')
    support_email = models.EmailField(blank=True, help_text='Shown to users who need help.')

    student_registration_open = models.BooleanField(default=True)
    supervisor_registration_open = models.BooleanField(default=True, help_text='University supervisors.')
    company_registration_open = models.BooleanField(default=True, help_text='Company supervisors and companies.')

    default_max_students = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(200)],
        help_text='Limit given to newly registered university supervisors (BR8).')
    max_upload_mb = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(50)], help_text='Largest file users can upload.')
    default_meeting_minutes = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(10), MaxValueValidator(240)])

    email_notifications = models.BooleanField(default=True, help_text='Send notification emails (dashboard alerts are always on).')

    ai_text_enabled = models.BooleanField(default=True, help_text='AI drafting and summaries. Matching always works.')
    ai_model = models.CharField(max_length=100, blank=True, help_text='Empty = choose the best available model automatically.')
    ai_user_hourly_limit = models.PositiveSmallIntegerField(
        default=20, validators=[MaxValueValidator(1000)], help_text='AI requests per user per hour (0 = no limit).')
    ai_timeout_seconds = models.PositiveSmallIntegerField(default=15, validators=[MinValueValidator(3), MaxValueValidator(60)])

    public_page_enabled = models.BooleanField(default=True, help_text='Show the public intern page to visitors.')
    backup_keep = models.PositiveSmallIntegerField(
        default=30, validators=[MinValueValidator(1), MaxValueValidator(365)], help_text='Number of backups to keep.')

    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')

    class Meta:
        verbose_name = 'site settings'
        verbose_name_plural = 'site settings'

    def __str__(self):
        return 'System settings'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        """The settings row, created on first use with defaults taken from .env."""
        obj = cls.objects.filter(pk=1).first()
        if obj is None:
            obj = cls(
                pk=1, max_upload_mb=settings.MAX_UPLOAD_SIZE_MB, ai_text_enabled=settings.AI_PROVIDER != 'none',
                ai_model=settings.AI_MODEL, ai_user_hourly_limit=settings.AI_USER_HOURLY_LIMIT,
                ai_timeout_seconds=settings.AI_TIMEOUT_SECONDS, backup_keep=settings.BACKUP_KEEP,
            )
            obj.save()
        return obj
