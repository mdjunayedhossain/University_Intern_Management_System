"""
Who may see a student's records (NF3, NF6).

Allowed: the student, the student's assigned university supervisor, the company supervisors
of the student's placement company (or the assigned company supervisor), and the admin.
Company supervisors may also see the profile/CV of students who applied to their posts (CSV-SR2.1).
"""

from django.db.models import Q

from .models import CompanySupervisorProfile, StudentProfile, SupervisorAssignment


def is_assigned_university_supervisor(user, student):
    """Current supervisor (active assignment). Required for every change: reviews, marks, tasks, decisions."""
    return SupervisorAssignment.objects.filter(
        student=student, is_active=True, university_supervisor__user=user,
    ).exists()


def supervised_previously(user, student):
    """
    Read-only access after completion: completing an internship ends the assignment (it frees a place under
    the BR8 limit), but the supervisor keeps read access to the finished internship's records (CSV-FR14 history).
    """
    return student.status == StudentProfile.Status.COMPLETED and SupervisorAssignment.objects.filter(
        student=student, is_active=False, university_supervisor__user=user).exists()


def university_supervisor_students_q(user, prefix=''):
    """Q for students a university supervisor may *view*: current ones, plus completed ones they supervised."""
    a = f'{prefix}supervisor_assignments__'
    return (Q(**{f'{a}is_active': True, f'{a}university_supervisor__user': user})
            | Q(**{f'{a}is_active': False, f'{a}university_supervisor__user': user,
                   f'{prefix}status': StudentProfile.Status.COMPLETED}))


def company_of(user):
    profile = CompanySupervisorProfile.objects.filter(user=user).select_related('company').first()
    return profile.company if profile else None


def is_company_supervisor_of(user, student):
    company = company_of(user)
    if company is None:
        return False
    if SupervisorAssignment.objects.filter(student=student, is_active=True, company_supervisor__user=user).exists():
        return True
    return student.placements.filter(internship__company=company).exists()


def is_applicant_to_company(user, student):
    company = company_of(user)
    if company is None:
        return False
    return student.applications.filter(internship__company=company).exclude(status='WITHDRAWN').exists()


def can_view_student(user, student, include_applicants=False):
    """True when ``user`` may read ``student``'s profile and records."""
    if not user.is_authenticated or not user.is_approved:
        return False
    if user.is_uims_admin or student.user_id == user.pk:
        return True
    if user.is_university_supervisor:
        return is_assigned_university_supervisor(user, student) or supervised_previously(user, student)
    if user.is_company_supervisor:
        if is_company_supervisor_of(user, student):
            return True
        return include_applicants and is_applicant_to_company(user, student)
    return False


def students_visible_to(user):
    """Queryset of students whose records ``user`` may see (excluding applicants)."""
    qs = StudentProfile.objects.select_related('user', 'department')
    if user.is_uims_admin:
        return qs
    if user.is_student:
        return qs.filter(user=user)
    if user.is_university_supervisor:
        return qs.filter(university_supervisor_students_q(user)).distinct()
    if user.is_company_supervisor:
        company = company_of(user)
        if company is None:
            return qs.none()
        return qs.filter(placements__internship__company=company).distinct()
    return qs.none()
