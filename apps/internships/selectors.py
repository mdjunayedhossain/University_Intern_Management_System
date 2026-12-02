"""Scoped read queries for internships, applications and placements (NF6)."""

from django.db.models import Count, Q
from django.utils import timezone

from apps.profiles.access import company_of

from .models import Application, Internship, Placement


def open_internships():
    """Only OPEN posts of approved companies whose deadline has not passed (STU-SR3.1)."""
    today = timezone.localdate()
    return Internship.objects.filter(status=Internship.Status.OPEN, company__access_status='APPROVED')\
        .filter(Q(application_deadline__isnull=True) | Q(application_deadline__gte=today))\
        .select_related('company')


def search_choices():
    qs = open_internships()
    return {
        'company': sorted(set(qs.values_list('company__name', flat=True))),
        'field': sorted(set(qs.values_list('field', flat=True))),
        'location': sorted(set(qs.values_list('location', flat=True))),
        'duration': sorted(set(qs.values_list('duration_weeks', flat=True))),
    }


def search_internships(*, q='', company='', field='', location='', duration=None):
    qs = open_internships()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(requirements__icontains=q)
                       | Q(company__name__icontains=q) | Q(field__icontains=q))
    if company:
        qs = qs.filter(company__name=company)
    if field:
        qs = qs.filter(field=field)
    if location:
        qs = qs.filter(location=location)
    if duration:
        qs = qs.filter(duration_weeks=duration)
    return qs.order_by('application_deadline', '-created_at')


def internships_for_company(user):
    company = company_of(user)
    if company is None:
        return Internship.objects.none()
    return Internship.objects.filter(company=company).annotate(
        applicant_count=Count('applications', filter=~Q(applications__status=Application.Status.WITHDRAWN)),
        selected_count=Count('applications', filter=Q(applications__status=Application.Status.SELECTED)),
    )


def applications_for_student(user):
    return Application.objects.filter(student__user=user).select_related('internship__company')


def applicants_for_company(user):
    company = company_of(user)
    if company is None:
        return Application.objects.none()
    return Application.objects.filter(internship__company=company).select_related(
        'student__user', 'student__department', 'internship')


def placements_for_user(user):
    qs = Placement.objects.select_related('student__user', 'student__department', 'internship__company')
    if user.is_uims_admin:
        return qs
    if user.is_student:
        return qs.filter(student__user=user)
    if user.is_university_supervisor:
        from apps.profiles.access import university_supervisor_students_q
        return qs.filter(university_supervisor_students_q(user, prefix='student__')).distinct()
    if user.is_company_supervisor:
        company = company_of(user)
        return qs.filter(internship__company=company) if company else qs.none()
    return qs.none()
