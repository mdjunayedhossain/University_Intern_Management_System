"""Analytics queries and report rows (ADM-SR6.1, ADM-FR9). Aggregates via the ORM."""

from django.apps import apps
from django.db.models import Count, Q
from django.utils import timezone


def _models():
    get = apps.get_model
    return (get('internships', 'Placement'), get('profiles', 'UniversitySupervisorProfile'),
            get('profiles', 'StudentProfile'), get('profiles', 'Company'), get('internships', 'Internship'))


def _filter_placements(qs, semester=None, department=None):
    if semester:
        qs = qs.filter(Q(internship__semester=semester) | Q(internship__semester__isnull=True,
                                                            start_date__gte=semester.start_date,
                                                            start_date__lte=semester.end_date))
    if department:
        qs = qs.filter(student__department=department)
    return qs


def overview(semester=None, department=None):
    Placement, Supervisor, Student, Company, Internship = _models()
    placements = _filter_placements(Placement.objects.all(), semester, department)
    students = Student.objects.filter(user__is_active=True)
    if department:
        students = students.filter(department=department)
    return {
        'students': students.count(),
        'active_interns': placements.filter(status__in=['ACTIVE', 'ON_HOLD']).count(),
        'on_hold': placements.filter(status='ON_HOLD').count(),
        'completed': placements.filter(status='COMPLETED').count(),
        'terminated': placements.filter(status='TERMINATED').count(),
        'companies': Company.objects.filter(access_status='APPROVED').count(),
        'open_internships': Internship.objects.filter(status='OPEN').count(),
        'supervisors': Supervisor.objects.filter(user__is_active=True).count(),
        'status_breakdown': list(students.values('status').annotate(n=Count('id')).order_by('status')),
    }


def workload(department=None):
    _, Supervisor, *_ = _models()
    qs = Supervisor.objects.filter(user__is_active=True).select_related('user', 'department')\
        .annotate(active=Count('assignments', filter=Q(assignments__is_active=True))).order_by('-active')
    if department:
        qs = qs.filter(department=department)
    return qs


REPORT_HEADERS = {
    'ACTIVE_INTERNS': ['Student', 'Student ID', 'Department', 'Company', 'Internship', 'Start', 'End', 'Status'],
    'COMPLETED_INTERNSHIPS': ['Student', 'Student ID', 'Department', 'Company', 'Internship', 'Completed', 'Total %',
                              'Grade level', 'Certificate'],
    'SUPERVISOR_WORKLOAD': ['Supervisor', 'Department', 'Designation', 'Active students', 'Limit', 'Load %'],
    'GRADES': ['Student', 'Student ID', 'Department', 'Company', 'Total %', 'Grade level'],
}


def report_rows(report_type, semester=None, department=None):
    """(headers, rows) for one report type. Values are plain Python types for PDF/Excel."""
    Placement, *_ = _models()
    placements = _filter_placements(
        Placement.objects.select_related('student__user', 'student__department', 'internship__company'), semester, department)
    headers = REPORT_HEADERS[report_type]
    rows = []
    if report_type == 'ACTIVE_INTERNS':
        for p in placements.filter(status__in=['ACTIVE', 'ON_HOLD']).order_by('student__student_id'):
            rows.append([p.student.user.get_full_name(), p.student.student_id, p.student.department.code,
                         p.internship.company.name, p.internship.title, p.start_date.isoformat(), p.end_date.isoformat(),
                         p.get_status_display()])
    elif report_type == 'COMPLETED_INTERNSHIPS':
        for p in placements.filter(status='COMPLETED').select_related('final_grade', 'certificate').order_by('-completed_at'):
            grade = getattr(p, 'final_grade', None)
            cert = getattr(p, 'certificate', None)
            rows.append([p.student.user.get_full_name(), p.student.student_id, p.student.department.code,
                         p.internship.company.name, p.internship.title,
                         timezone.localdate(p.completed_at).isoformat() if p.completed_at else '',
                         grade.total_percentage if grade else '', grade.grade_level if grade else '',
                         cert.certificate_no if cert else ''])
    elif report_type == 'SUPERVISOR_WORKLOAD':
        for s in workload(department):
            rows.append([s.user.get_full_name(), s.department.code, s.designation, s.active, s.max_students,
                         round(s.active * 100 / s.max_students) if s.max_students else 0])
    elif report_type == 'GRADES':
        for p in placements.filter(final_grade__isnull=False).select_related('final_grade').order_by('-final_grade__total_percentage'):
            rows.append([p.student.user.get_full_name(), p.student.student_id, p.student.department.code,
                         p.internship.company.name, p.final_grade.total_percentage, p.final_grade.grade_level])
    return headers, rows
