"""Dashboard data per role (DESIGN.md §2.3). Read-only."""

from datetime import timedelta

from django.db.models import Count, Exists, F, OuterRef, Q
from django.utils import timezone

from apps.accounts.models import User
from apps.extensions.models import ExtensionRequest
from apps.internships.models import Application, Internship, Placement
from apps.internships.selectors import internships_for_company, placements_for_user
from apps.meetings.models import Meeting, MeetingRequest
from apps.profiles.access import company_of
from apps.profiles.models import Company, StudentProfile, UniversitySupervisorProfile
from apps.proposals.models import ProjectProposal
from apps.tasks.models import TaskReview, TaskSubmission

from .selectors import journey_for_student
from .services import announcements_for


def _upcoming_meetings(user):
    now = timezone.now()
    qs = Meeting.objects.filter(scheduled_at__gte=now - timedelta(hours=1))\
        .exclude(status__in=[Meeting.Status.CANCELLED, Meeting.Status.COMPLETED]).select_related('student__user', 'organizer')
    if user.is_student:
        qs = qs.filter(student__user=user)
    else:
        qs = qs.filter(organizer=user)
    return qs.order_by('scheduled_at')[:4]


def student_dashboard(user):
    student = user.student_profile
    rail = journey_for_student(student)
    placement = rail['placement']
    now = timezone.now()
    deadlines = []
    if placement and placement.status in Placement.ONGOING:
        deadlines = placement.tasks.filter(deadline__gte=now - timedelta(days=7))\
            .annotate(done=Exists(TaskSubmission.objects.filter(task=OuterRef('pk'))))\
            .filter(done=False).order_by('deadline')[:4]
    assignment = student.supervisor_assignments.filter(is_active=True)\
        .select_related('university_supervisor__user', 'company_supervisor__user').first()
    return {
        'student': student, 'rail': rail, 'placement': placement, 'assignment': assignment,
        'proposal': student.proposals.first(),
        'deadlines': deadlines, 'now': now,
        'meetings': _upcoming_meetings(user),
        'applications': student.applications.select_related('internship__company')[:5],
        'announcements': announcements_for(user)[:3],
    }


def university_supervisor_dashboard(user):
    supervisor = user.university_supervisor_profile
    assignments = supervisor.assignments.filter(is_active=True).select_related('student__user', 'student__department')
    rows = [{'student': a.student, 'rail': journey_for_student(a.student)} for a in assignments[:8]]
    students = [a.student for a in assignments]
    my_reviews = TaskReview.objects.filter(submission=OuterRef('pk'), reviewer=user)
    waiting_reviews = TaskSubmission.objects.filter(placement__student__in=students,
                                                    placement__status__in=Placement.ONGOING)\
        .annotate(mine=Exists(my_reviews)).filter(mine=False).count()
    extensions = ExtensionRequest.objects.filter(placement__student__in=students, status='PENDING')\
        .exclude(opinions__given_by_role='UNIVERSITY').count()
    status_counts = {s: 0 for s in StudentProfile.Status.values}
    for s in students:
        status_counts[s.status] += 1
    return {
        'supervisor': supervisor, 'count': len(students), 'rows': rows, 'status_counts': status_counts,
        'limit_reached': len(students) >= supervisor.max_students,
        'pending_proposals': ProjectProposal.objects.filter(student__in=students, status='PENDING').count(),
        'waiting_reviews': waiting_reviews, 'extensions': extensions,
        'meeting_requests': MeetingRequest.objects.filter(supervisor=user, status='PENDING').count(),
        'meetings': _upcoming_meetings(user), 'announcements': announcements_for(user)[:3],
    }


def company_supervisor_dashboard(user):
    company = company_of(user)
    posts = internships_for_company(user).filter(status=Internship.Status.OPEN).order_by('-created_at')[:5]
    placements = placements_for_user(user).filter(status__in=Placement.ONGOING)
    my_reviews = TaskReview.objects.filter(submission=OuterRef('pk'), reviewer=user)
    return {
        'company': company, 'posts': posts,
        'new_applicants': Application.objects.filter(internship__company=company, status=Application.Status.APPLIED).count(),
        'shortlisted': Application.objects.filter(internship__company=company, status=Application.Status.SHORTLISTED).count(),
        'interns': placements.count(),
        'waiting_reviews': TaskSubmission.objects.filter(placement__in=placements).annotate(mine=Exists(my_reviews))
        .filter(mine=False).count(),
        'need_final': placements.exclude(evaluations__component__component='COMPANY_SUPERVISOR')
        .select_related('student__user')[:5],
        'extensions': ExtensionRequest.objects.filter(placement__in=placements, status='PENDING')
        .exclude(opinions__given_by_role='COMPANY').count(),
        'meetings': _upcoming_meetings(user), 'announcements': announcements_for(user)[:3],
    }


def admin_dashboard(user):
    active_users = User.objects.filter(is_active=True)
    pending_ext = ExtensionRequest.objects.filter(status='PENDING').annotate(n=Count('opinions'))
    return {
        'kpis': [
            ('Students', StudentProfile.objects.filter(user__is_active=True).count(), 'accounts:user_list', '?role=STUDENT'),
            ('Supervisors', active_users.filter(role__in=['UNIVERSITY_SUPERVISOR', 'COMPANY_SUPERVISOR']).count(),
             'accounts:user_list', '?role=UNIVERSITY_SUPERVISOR'),
            ('Companies', Company.objects.filter(access_status='APPROVED').count(), 'profiles:company_requests', '?status=APPROVED'),
            ('Internships', Internship.objects.exclude(status=Internship.Status.DRAFT).count(), 'internships:placement_list', ''),
            ('Active interns', Placement.objects.filter(status__in=Placement.ONGOING).count(), 'internships:placement_list', '?status=ACTIVE'),
        ],
        'pending_accounts': active_users.filter(approval_status='PENDING').order_by('date_joined')[:6],
        'pending_account_count': active_users.filter(approval_status='PENDING').count(),
        'pending_companies': Company.objects.filter(access_status='PENDING').count(),
        'extensions_ready': pending_ext.filter(n__gte=2).count(),
        'extensions_waiting': pending_ext.filter(n__lt=2).count(),
        'unassigned': StudentProfile.objects.filter(user__is_active=True, user__approval_status='APPROVED')
        .exclude(supervisor_assignments__is_active=True).count(),
        'full_supervisors': UniversitySupervisorProfile.objects.annotate(
            active=Count('assignments', filter=Q(assignments__is_active=True))).filter(active__gte=F('max_students')).count(),
        'announcements': announcements_for(user)[:3],
    }
