"""Grading weights, marks, final grade, final report, certificate and completion (BR5, BR6, NF7, CSV-FR13–14)."""

from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.core.exporters import SimplePDF
from apps.core.models import Semester
from apps.internships.models import Placement
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.profiles.access import company_of, is_assigned_university_supervisor
from apps.profiles.models import StudentProfile
from apps.reports.services import record_audit

from .models import Certificate, Evaluation, FinalGrade, FinalReport, GradingComponent

C = GradingComponent.Component
CLOSED = (Placement.Status.COMPLETED, Placement.Status.TERMINATED)


# --- Grading weights (ADM-FR7, BR5, Q12, Q13) ----------------------------------------------------------------------

@transaction.atomic
def set_grading_weights(*, actor, semester, weights, request=None):
    """``weights``: {component code: Decimal}. All three components; total must be exactly 100."""
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin sets grading weights.')
    if set(weights) != set(C.values):
        raise ValidationError('Set a weight for all three components.')
    total = sum(Decimal(str(w)) for w in weights.values())
    if total != Decimal('100'):
        raise ValidationError(f'The weights must total 100%. They currently total {format(total.normalize(), 'f')}%.')
    old = {g.component: str(g.weight) for g in semester.grading_components.all()}
    if old and Evaluation.objects.filter(component__semester=semester).exists():
        changed = any(Decimal(old.get(k, '-1')) != Decimal(str(v)) for k, v in weights.items())
        if changed:
            raise ValidationError('Marks were already entered with these weights, so they can no longer change.')
    for code, weight in weights.items():
        GradingComponent.objects.update_or_create(semester=semester, component=code, defaults={'weight': weight})
    record_audit(actor, 'GRADING_WEIGHTS_CHANGED', semester, old=old or None,
                 new={k: str(v) for k, v in weights.items()}, request=request)


def semester_for(placement):
    return placement.internship.semester or Semester.objects.filter(is_current=True).first()


def components_for(placement):
    semester = semester_for(placement)
    if semester is None:
        return {}
    return {g.component: g for g in semester.grading_components.all()}


# --- Marks (USV-SR4.1, CSV-SR4.1, NF7) -----------------------------------------------------------------------------

def can_grade(actor, placement, component):
    if component in (C.UNIVERSITY_SUPERVISOR, C.FINAL_REPORT):
        return actor.is_university_supervisor and is_assigned_university_supervisor(actor, placement.student)
    if component == C.COMPANY_SUPERVISOR:
        company = company_of(actor) if actor.is_company_supervisor else None
        return company is not None and placement.internship.company_id == company.pk
    return False


@transaction.atomic
def save_marks(*, actor, placement, component, marks, comments='', request=None):
    """Create or change one component's marks; every change is audited (NF7)."""
    placement = Placement.objects.select_for_update().select_related('internship__semester', 'student__user').get(pk=placement.pk)
    if placement.status in CLOSED:
        raise ValidationError('This internship is closed; its records cannot be changed.')
    if not can_grade(actor, placement, component):
        raise ValidationError('You cannot enter marks for this component.')
    comps = components_for(placement)
    if component not in comps:
        raise ValidationError('The admin has not set the grading weights for this semester yet.')
    marks = Decimal(str(marks))
    if not Decimal('0') <= marks <= Decimal('100'):
        raise ValidationError({'marks': 'Marks must be between 0 and 100.'})
    evaluation = Evaluation.objects.filter(placement=placement, component=comps[component]).first()
    old = None
    if evaluation is None:
        evaluation = Evaluation(placement=placement, component=comps[component], evaluator=actor)
        action = 'MARKS_ENTERED'
    else:
        old = {'marks': str(evaluation.marks), 'comments': evaluation.comments}
        action = 'MARKS_CHANGED'
    evaluation.marks = marks
    evaluation.comments = (comments or '').strip()
    evaluation.evaluator = actor
    evaluation.full_clean()
    evaluation.save()
    record_audit(actor, action, evaluation, old=old, new={'component': component, 'marks': str(marks)}, request=request)
    compute_final_grade(placement=placement, actor=actor, request=request)
    return evaluation


def weighted_total(placement):
    """BR5: sum(marks × weight / 100) when all components exist, else None."""
    comps = components_for(placement)
    evaluations = {e.component.component: e for e in placement.evaluations.select_related('component')}
    if not comps or set(evaluations) != set(C.values):
        return None
    total = sum(evaluations[c].marks * comps[c].weight / Decimal('100') for c in C.values)
    return total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def compute_final_grade(*, placement, actor=None, request=None):
    total = weighted_total(placement)
    if total is None:
        return None
    grade, created = FinalGrade.objects.update_or_create(placement=placement, defaults={'total_percentage': total})
    grade.refresh_from_db()
    record_audit(actor, 'FINAL_GRADE_COMPUTED', grade, new={'total': str(total), 'grade_level': grade.grade_level},
                 request=request)
    if created:
        notify(placement.student.user, Notification.EventType.EVALUATION, 'Your final grade is ready',
               f'Your internship grade is {total}% ({grade.grade_level}).', reverse('evaluations:student_result'))
    return grade


# --- Final report (student) ----------------------------------------------------------------------------------------

@transaction.atomic
def submit_final_report(*, actor, report_file, presentation_file=None):
    placement = Placement.objects.filter(student__user=actor).exclude(status__in=CLOSED).first()
    if placement is None:
        raise ValidationError('You need an ongoing internship to upload a final report.')
    report = FinalReport.objects.filter(placement=placement).first() or FinalReport(placement=placement)
    report.report_file = report_file
    if presentation_file:
        report.presentation_file = presentation_file
    report.full_clean()
    report.save()
    assignment = placement.student.supervisor_assignments.filter(is_active=True).select_related('university_supervisor__user').first()
    if assignment:
        notify(assignment.university_supervisor.user, Notification.EventType.EVALUATION, 'Final report uploaded',
               f'{actor.get_full_name()} uploaded the final report.',
               reverse('evaluations:grade_student', args=[placement.pk]), send_email=False)
    return report


# --- Certificate (CSV-SR4.2, CSV-FR13, Q14) ------------------------------------------------------------------------

def certificate_pdf(certificate):
    placement = certificate.placement
    student = placement.student
    pdf = SimplePDF(title=f'Internship certificate {certificate.certificate_no}', landscape=True)
    w, h = pdf.width, pdf.height
    pdf.rect(0, 0, w, h, fill='#FFFFFF')
    pdf.rect(24, 24, w - 48, h - 48, stroke='#1F3A5F', line_width=2)
    pdf.rect(32, 32, w - 64, h - 64, stroke='#F2A93B', line_width=1)
    pdf.rect(32, h - 96, w - 64, 64, fill='#10233A')
    from apps.core.site import site_settings
    pdf.text(w / 2, h - 72, site_settings().university_name, size=16, bold=True, color='#FFFFFF', align='center')
    pdf.text(w / 2, h - 150, 'Certificate of Internship Completion', size=28, bold=True, color='#1F3A5F', align='center')
    pdf.text(w / 2, h - 190, 'This is to certify that', size=13, color='#5A6575', align='center')
    pdf.text(w / 2, h - 228, student.user.get_full_name() or student.user.username, size=26, bold=True, align='center')
    pdf.line(w / 2 - 180, h - 238, w / 2 + 180, h - 238, color='#F2A93B', width=1.5)
    pdf.text(w / 2, h - 262, f'Student ID {student.student_id}  -  {student.department.name}', size=12, color='#5A6575',
             align='center')
    pdf.text(w / 2, h - 300, f'has successfully completed the internship "{placement.internship.title}"', size=14,
             align='center')
    pdf.text(w / 2, h - 322, f'at {placement.internship.company.name}', size=14, bold=True, align='center')
    pdf.text(w / 2, h - 344, f'from {placement.start_date:%d %B %Y} to {placement.end_date:%d %B %Y}.', size=13,
             align='center')
    grade = getattr(placement, 'final_grade', None)
    if grade:
        pdf.text(w / 2, h - 372, f'Final result: {grade.grade_level} ({grade.total_percentage}%)', size=12,
                 color='#138A7E', bold=True, align='center')
    pdf.line(90, 110, 300, 110, color='#1B2430')
    pdf.text(195, 94, certificate.issued_by.get_full_name(), size=11, bold=True, align='center')
    pdf.text(195, 79, f'Company Supervisor, {placement.internship.company.name}', size=9, color='#5A6575', align='center')
    pdf.text(w - 195, 110, timezone.localtime(certificate.issued_at).strftime('%d %B %Y'), size=11, align='center')
    pdf.line(w - 300, 104, w - 90, 104, color='#1B2430')
    pdf.text(w - 195, 88, 'Date of issue', size=9, color='#5A6575', align='center')
    pdf.text(w / 2, 50, f'Certificate No. {certificate.certificate_no}', size=10, color='#5A6575', align='center')
    return pdf.render()


@transaction.atomic
def issue_certificate(*, actor, placement, request=None):
    placement = Placement.objects.select_for_update().select_related('student__user', 'student__department',
                                                                     'internship__company').get(pk=placement.pk)
    if not can_grade(actor, placement, C.COMPANY_SUPERVISOR):
        raise ValidationError('Only a supervisor of the placement company can issue the certificate.')
    if hasattr(placement, 'certificate'):
        raise ValidationError('A certificate was already issued for this internship.')
    if placement.status == Placement.Status.TERMINATED:
        raise ValidationError('A terminated internship cannot receive a certificate.')
    if not placement.evaluations.filter(component__component=C.COMPANY_SUPERVISOR).exists():
        raise ValidationError('Submit the final evaluation before issuing the certificate.')
    number = f'UIMS-{timezone.now():%Y}-{placement.pk:05d}'
    certificate = Certificate.objects.create(placement=placement, certificate_no=number, issued_by=actor)
    certificate.pdf_file.save(f'certificate-{number}.pdf', ContentFile(certificate_pdf(certificate)), save=True)
    record_audit(actor, 'CERTIFICATE_ISSUED', certificate, new={'certificate_no': number}, request=request)
    notify(placement.student.user, Notification.EventType.EVALUATION, 'Your internship certificate is ready',
           f'{placement.internship.company.name} issued your completion certificate ({number}).',
           reverse('evaluations:student_result'))
    return certificate


# --- Completion (CSV-SR4.3, CSV-FR14, BR9) -------------------------------------------------------------------------

@transaction.atomic
def complete_placement(*, actor, placement, request=None):
    placement = Placement.objects.select_for_update().select_related('student__user').get(pk=placement.pk)
    allowed = actor.is_uims_admin or (actor.is_university_supervisor
                                      and is_assigned_university_supervisor(actor, placement.student))
    if not allowed:
        raise ValidationError('You cannot complete this internship.')
    if placement.status != Placement.Status.ACTIVE:
        raise ValidationError('Only an active internship can be completed.')
    if not hasattr(placement, 'final_grade'):
        raise ValidationError('All marks must be entered (final grade computed) before completing the internship.')
    placement.status = Placement.Status.COMPLETED
    placement.completed_at = timezone.now()
    placement.save(update_fields=['status', 'completed_at'])
    student = placement.student
    student.status = StudentProfile.Status.COMPLETED
    student.save(update_fields=['status', 'updated_at'])
    student.supervisor_assignments.filter(is_active=True).update(is_active=False)
    record_audit(actor, 'PLACEMENT_COMPLETED', placement, old={'status': 'ACTIVE'}, new={'status': 'COMPLETED'},
                 request=request)
    notify(student.user, Notification.EventType.EVALUATION, 'Internship completed',
           'Your internship is marked as completed. Congratulations!', reverse('evaluations:student_result'))
    return placement
