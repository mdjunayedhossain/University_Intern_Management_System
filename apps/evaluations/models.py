from decimal import Decimal

from django.conf import settings
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.validators import validate_file_size

PERCENT_VALIDATORS = [MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))]

# BR6: grade levels (lower bound in percent, label).
GRADE_BANDS = [
    (Decimal('90'), 'Excellent'),
    (Decimal('80'), 'Good'),
    (Decimal('70'), 'Satisfactory'),
    (Decimal('60'), 'Need Improvement'),
    (Decimal('0'), 'Poor'),
]


def grade_level_for(percentage):
    """Convert a percentage into its BR6 grade level."""
    for lower_bound, label in GRADE_BANDS:
        if percentage >= lower_bound:
            return label
    return 'Poor'


class GradingComponent(models.Model):
    """BR5: weight of each part of the final mark, set by the admin per semester."""

    class Component(models.TextChoices):
        UNIVERSITY_SUPERVISOR = 'UNIVERSITY_SUPERVISOR', 'University Supervisor marks'
        COMPANY_SUPERVISOR = 'COMPANY_SUPERVISOR', 'Company Supervisor evaluation'
        FINAL_REPORT = 'FINAL_REPORT', 'Final Report / Presentation'

    semester = models.ForeignKey('core.Semester', on_delete=models.CASCADE, related_name='grading_components')
    component = models.CharField(max_length=25, choices=Component.choices)
    weight = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT_VALIDATORS,
                                 help_text='Percentage of the final mark.')

    class Meta:
        ordering = ['semester', 'component']
        constraints = [
            models.UniqueConstraint(fields=['semester', 'component'], name='unique_component_per_semester'),
            models.CheckConstraint(condition=models.Q(weight__gte=0, weight__lte=100), name='component_weight_range'),
        ]

    def __str__(self):
        return f'{self.semester}: {self.get_component_display()} ({self.weight}%)'


class FinalReport(models.Model):
    placement = models.OneToOneField('internships.Placement', on_delete=models.CASCADE, related_name='final_report')
    report_file = models.FileField(upload_to='final_reports/%Y/', validators=[FileExtensionValidator(['pdf', 'doc', 'docx']), validate_file_size])
    presentation_file = models.FileField(
        upload_to='final_reports/%Y/', blank=True,
        validators=[FileExtensionValidator(['pdf', 'ppt', 'pptx']), validate_file_size],
    )
    submitted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Final report - {self.placement}'


class Evaluation(models.Model):
    """Marks for one grading component of a placement."""

    placement = models.ForeignKey('internships.Placement', on_delete=models.CASCADE, related_name='evaluations')
    component = models.ForeignKey(GradingComponent, on_delete=models.PROTECT, related_name='evaluations')
    evaluator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='evaluations_given')
    marks = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT_VALIDATORS,
                                help_text='Marks out of 100.')
    comments = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['placement', 'component']
        constraints = [
            models.UniqueConstraint(fields=['placement', 'component'], name='one_evaluation_per_component'),
            models.CheckConstraint(condition=models.Q(marks__gte=0, marks__lte=100), name='evaluation_marks_range'),
        ]

    def __str__(self):
        return f'{self.placement} - {self.component.get_component_display()}: {self.marks}'


class FinalGrade(models.Model):
    placement = models.OneToOneField('internships.Placement', on_delete=models.CASCADE, related_name='final_grade')
    total_percentage = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT_VALIDATORS)
    grade_level = models.CharField(max_length=20)
    computed_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.placement}: {self.total_percentage}% ({self.grade_level})'

    def save(self, *args, **kwargs):
        self.grade_level = grade_level_for(self.total_percentage)
        super().save(*args, **kwargs)


class Certificate(models.Model):
    placement = models.OneToOneField('internships.Placement', on_delete=models.PROTECT, related_name='certificate')
    certificate_no = models.CharField(max_length=40, unique=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='certificates_issued')
    issued_at = models.DateTimeField(auto_now_add=True)
    pdf_file = models.FileField(upload_to='certificates/%Y/', blank=True)

    class Meta:
        ordering = ['-issued_at']

    def __str__(self):
        return self.certificate_no
