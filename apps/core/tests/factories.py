"""Plain builder functions for tests (CONVENTIONS §11). No factory library."""

import itertools
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import Department, User
from apps.core.models import Semester
from apps.evaluations.models import GradingComponent
from apps.internships.models import Application, Internship, Placement
from apps.profiles.models import (
    Company,
    CompanySupervisorProfile,
    StudentProfile,
    SupervisorAssignment,
    UniversitySupervisorProfile,
)

PASSWORD = 'Campus-Pass-2027'
_seq = itertools.count(1)


def _n():
    return next(_seq)


def department(name=None, code=None):
    n = _n()
    return Department.objects.create(name=name or f'Department {n}', code=code or f'D{n}')


def user(role=User.Role.STUDENT, approved=True, **extra):
    n = _n()
    username = extra.pop('username', f'user{n}')
    u = User.objects.create_user(
        username=username, email=extra.pop('email', f'{username}@example.edu'), password=PASSWORD,
        first_name=extra.pop('first_name', 'Test'), last_name=extra.pop('last_name', f'User{n}'),
        role=role, approval_status=User.ApprovalStatus.APPROVED if approved else User.ApprovalStatus.PENDING,
        **extra,
    )
    return u


def admin_user(**extra):
    return user(User.Role.ADMIN, **extra)


def student(approved=True, dept=None, **profile):
    u = user(User.Role.STUDENT, approved=approved)
    return StudentProfile.objects.create(
        user=u, student_id=profile.pop('student_id', f'S{_n():05d}'), department=dept or department(),
        skills=profile.pop('skills', 'python, django'), **profile,
    )


def university_supervisor(approved=True, dept=None, max_students=10):
    u = user(User.Role.UNIVERSITY_SUPERVISOR, approved=approved)
    return UniversitySupervisorProfile.objects.create(user=u, department=dept or department(), max_students=max_students)


def company(access=Company.AccessStatus.APPROVED, **extra):
    return Company.objects.create(name=extra.pop('name', f'Company {_n()}'), access_status=access, **extra)


def company_supervisor(approved=True, comp=None):
    u = user(User.Role.COMPANY_SUPERVISOR, approved=approved)
    return CompanySupervisorProfile.objects.create(user=u, company=comp or company())


def semester(current=True, **extra):
    today = timezone.localdate()
    sem = Semester.objects.create(
        term=extra.pop('term', Semester.Term.SPRING), year=extra.pop('year', 2000 + _n()),
        start_date=extra.pop('start_date', today - timedelta(days=30)),
        end_date=extra.pop('end_date', today + timedelta(days=90)), is_current=current, **extra,
    )
    return sem


def grading(sem, university=40, company=40, report=20):
    weights = {
        GradingComponent.Component.UNIVERSITY_SUPERVISOR: university,
        GradingComponent.Component.COMPANY_SUPERVISOR: company,
        GradingComponent.Component.FINAL_REPORT: report,
    }
    return {k: GradingComponent.objects.create(semester=sem, component=k, weight=Decimal(v)) for k, v in weights.items()}


def internship(comp=None, status=Internship.Status.OPEN, posted_by=None, **extra):
    comp = comp or (posted_by.company if posted_by else company())
    return Internship.objects.create(
        company=comp, posted_by=posted_by, title=extra.pop('title', 'Backend Developer Intern'),
        description=extra.pop('description', 'Build REST services.'),
        requirements=extra.pop('requirements', 'python, django, sql'),
        field=extra.pop('field', 'Web Development'), location=extra.pop('location', 'Dhaka'),
        duration_weeks=extra.pop('duration_weeks', 12), slots=extra.pop('slots', 2), status=status, **extra,
    )


def application(stu=None, intern=None, status=Application.Status.APPLIED):
    return Application.objects.create(student=stu or student(), internship=intern or internship(), status=status)


def placement(stu=None, intern=None, **extra):
    stu = stu or student()
    intern = intern or internship()
    app = Application.objects.create(student=stu, internship=intern, status=Application.Status.SELECTED)
    today = timezone.localdate()
    p = Placement.objects.create(
        application=app, student=stu, internship=intern, start_date=extra.pop('start_date', today - timedelta(days=10)),
        end_date=extra.pop('end_date', today + timedelta(days=74)), **extra,
    )
    stu.status = StudentProfile.Status.ACTIVE
    stu.save(update_fields=['status'])
    return p


def assign(stu, usv, csv=None, by=None):
    return SupervisorAssignment.objects.create(student=stu, university_supervisor=usv, company_supervisor=csv,
                                               assigned_by=by)


def full_placement():
    """Student placed at a company with both supervisors assigned. Returns a dict of the parts."""
    sem = semester()
    comps = grading(sem)
    csv = company_supervisor()
    usv = university_supervisor()
    stu = student()
    intern = internship(comp=csv.company, posted_by=csv, semester=sem)
    p = placement(stu, intern)
    assign(stu, usv, csv)
    return {'semester': sem, 'components': comps, 'csv': csv, 'usv': usv, 'student': stu, 'internship': intern,
            'placement': p}
