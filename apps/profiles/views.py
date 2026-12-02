"""Profiles, company access requests, assignments and supervisor student lists."""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import (
    ADMIN,
    COMPANY_SUPERVISOR,
    STUDENT,
    UNIVERSITY_SUPERVISOR,
    approved_required,
    role_required,
)
from apps.core.ai import suggest_allocation
from apps.core.forms import apply_model_validation
from apps.core.selectors import current_placement, journey_for_student, placement_progress
from apps.core.utils import paginate

from . import services
from .access import can_view_student, company_of
from .forms import (
    AssignmentFilterForm,
    AssignmentForm,
    CompanyForm,
    CompanyReviewForm,
    CompanySupervisorProfileForm,
    MaxStudentsForm,
    StudentProfileForm,
    UniversitySupervisorProfileForm,
    UserBasicsForm,
)
from .models import Company, StudentProfile, SupervisorAssignment, UniversitySupervisorProfile

PROFILE_FORMS = {
    STUDENT: ('student_profile', StudentProfileForm),
    UNIVERSITY_SUPERVISOR: ('university_supervisor_profile', UniversitySupervisorProfileForm),
    COMPANY_SUPERVISOR: ('company_supervisor_profile', CompanySupervisorProfileForm),
}


@approved_required
def my_profile(request):
    """
    Own profile for every role (STU-SR1.4, USV-SR1.1, CSV-SR1.1, and the University Admin):
    personal details for everyone, plus the role profile where the role has one.
    """
    attr, form_class = PROFILE_FORMS.get(request.user.role, (None, None))
    profile = getattr(request.user, attr, None) if attr else None
    user_form = UserBasicsForm(request.POST or None, request.FILES or None, instance=request.user, prefix='user')
    profile_form = form_class(request.POST or None, request.FILES or None, instance=profile, prefix='profile') \
        if profile is not None else None
    if request.method == 'POST':
        forms_ok = user_form.is_valid() and (profile_form is None or profile_form.is_valid())
        if forms_ok:
            try:
                if profile is None:
                    services.update_user(user=request.user,
                                         user_data={k: user_form.cleaned_data[k] for k in user_form.fields})
                else:
                    services.update_profile(
                        user=request.user, user_data={k: user_form.cleaned_data[k] for k in user_form.fields},
                        profile=profile, profile_data={k: profile_form.cleaned_data[k] for k in profile_form.fields},
                    )
            except ValidationError as exc:
                apply_model_validation(profile_form or user_form, exc)
            else:
                messages.success(request, 'Your profile is saved.')
                return redirect('profiles:my_profile')
    return render(request, 'profiles/my_profile.html',
                  {'user_form': user_form, 'profile_form': profile_form, 'profile': profile})


@approved_required
def change_password(request):
    """Every user can change their own password; they stay logged in afterwards."""
    """
    Step 1: email a verification code to the account address (proves the user controls it, FB-006).
    Step 2: code + new password.
    """
    from django.contrib.auth import update_session_auth_hash

    from apps.accounts.forms import CodeAndNewPasswordForm
    from apps.accounts.verification import issue_code, use_code
    from apps.accounts.views import mask_email
    from apps.reports.services import record_audit

    user = request.user
    code_sent = request.session.get('password_change_code_sent') == user.pk
    form = CodeAndNewPasswordForm(user=user)
    if request.method == 'POST' and request.POST.get('action') == 'send':
        try:
            _sent, dev_code = issue_code(user, 'PASSWORD_CHANGE')
        except ValidationError as exc:
            messages.warning(request, ' '.join(exc.messages))
        else:
            request.session['password_change_code_sent'] = user.pk
            messages.success(request, f'We sent a 6-digit code to {mask_email(user.email)}. It expires in 10 minutes.')
            if dev_code:
                messages.warning(request, f'Development mode: this demo address cannot receive email. Your code is {dev_code}.')
        return redirect('profiles:change_password')
    if request.method == 'POST':
        form = CodeAndNewPasswordForm(request.POST, user=user)
        if form.is_valid():
            try:
                use_code(user, 'PASSWORD_CHANGE', form.cleaned_data['code'])
            except ValidationError as exc:
                form.add_error('code', exc.messages[0])
            else:
                user.set_password(form.cleaned_data['new_password1'])
                user.save(update_fields=['password'])
                update_session_auth_hash(request, user)
                record_audit(user, 'PASSWORD_CHANGED', user, request=request)
                request.session.pop('password_change_code_sent', None)
                messages.success(request, 'Your password was changed.')
                return redirect('profiles:my_profile')
    return render(request, 'profiles/change_password.html',
                  {'form': form, 'code_sent': code_sent, 'masked_email': mask_email(user.email)})


@role_required(COMPANY_SUPERVISOR)
def company_profile(request):
    company = company_of(request.user)
    if company is None:
        raise Http404
    form = CompanyForm(request.POST or None, instance=company)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Company profile saved.')
        return redirect('profiles:company_profile')
    supervisors = company.supervisors.select_related('user')
    return render(request, 'profiles/company_profile.html', {'form': form, 'company': company, 'supervisors': supervisors})


@approved_required
def student_detail(request, pk):
    """Student profile + progress overview (USV-SR4.3). Applicants' profile/CV for company supervisors (CSV-SR2.1)."""
    student = get_object_or_404(StudentProfile.objects.select_related('user', 'department'), pk=pk)
    if not can_view_student(request.user, student, include_applicants=True):
        raise Http404
    full_access = can_view_student(request.user, student)
    context = {'student': student, 'full_access': full_access}
    if full_access:
        placement = current_placement(student)
        context.update({
            'rail': journey_for_student(student),
            'placement': placement,
            'progress': placement_progress(placement),
            'assignment': student.supervisor_assignments.filter(is_active=True).select_related(
                'university_supervisor__user', 'company_supervisor__user').first(),
            'proposals': student.proposals.all()[:5],
            'submissions': placement.submissions.select_related('task').prefetch_related('reviews')[:10] if placement else [],
            'meetings': student.meetings.select_related('organizer')[:5],
            'evaluations': placement.evaluations.select_related('component', 'evaluator') if placement else [],
            'final_grade': getattr(placement, 'final_grade', None) if placement else None,
        })
    return render(request, 'profiles/student_detail.html', context)


# --- University supervisor (USV-SR1.2–1.4, USV-FR2–FR3) ------------------------------------------------------------

@role_required(UNIVERSITY_SUPERVISOR)
def my_students(request):
    supervisor = request.user.university_supervisor_profile
    assignments = supervisor.assignments.filter(is_active=True).select_related(
        'student__user', 'student__department', 'company_supervisor__company')
    rows = []
    for a in assignments:
        rail = journey_for_student(a.student)
        rows.append({'assignment': a, 'student': a.student, 'rail': rail, 'progress': rail['progress']})
    status = request.GET.get('status', '')
    if status in StudentProfile.Status.values:
        rows = [r for r in rows if r['student'].status == status]
    return render(request, 'profiles/my_students.html', {
        'supervisor': supervisor, 'rows': rows, 'count': assignments.count(), 'status': status,
        'statuses': StudentProfile.Status.choices,
    })


# --- Admin: company access requests (ADM-UR3) ------------------------------------------------------------------------

@role_required(ADMIN)
def company_requests(request):
    status = request.GET.get('status', 'PENDING')
    companies = Company.objects.annotate(supervisor_count=Count('supervisors')).prefetch_related('supervisors__user')
    if status in Company.AccessStatus.values:
        companies = companies.filter(access_status=status)
    companies = companies.order_by('access_requested_at')
    page = paginate(request, companies)
    counts = dict(Company.objects.values_list('access_status').annotate(n=Count('id')))
    return render(request, 'profiles/company_requests.html', {
        'page_obj': page, 'companies': page.object_list, 'status': status, 'counts': counts,
        'statuses': Company.AccessStatus.choices, 'form': CompanyReviewForm(),
    })


@role_required(ADMIN)
@require_POST
def company_review(request, pk, decision):
    company = get_object_or_404(Company, pk=pk)
    if decision not in ('approve', 'reject'):
        raise Http404
    form = CompanyReviewForm(request.POST)
    remark = form.cleaned_data['remark'] if form.is_valid() else ''
    try:
        company = services.review_company_access(actor=request.user, company=company,
                                                 approve=decision == 'approve', remark=remark, request=request)
        text = f'{company.name}: access {"approved" if decision == "approve" else "rejected"}.'
        if company.accounts_approved:
            n = company.accounts_approved
            text += f' {n} waiting supervisor account{"s" if n > 1 else ""} approved as well.'
        messages.success(request, text)
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('profiles:company_requests')


# --- Admin: assignments and supervisor limits (ADM-FR5, ADM-FR6, BR8) -----------------------------------------------

@role_required(ADMIN)
def assignments(request):
    form = AssignmentFilterForm(request.GET or None)
    students = StudentProfile.objects.filter(user__is_active=True, user__approval_status='APPROVED').select_related(
        'user', 'department').prefetch_related('supervisor_assignments__university_supervisor__user',
                                               'supervisor_assignments__company_supervisor__user')
    show = 'unassigned'
    if form.is_valid():
        c = form.cleaned_data
        show = c['show'] or 'unassigned'
        if c['department']:
            students = students.filter(department=c['department'])
        if c['q']:
            students = students.filter(Q(student_id__icontains=c['q']) | Q(user__first_name__icontains=c['q'])
                                       | Q(user__last_name__icontains=c['q']))
    active = SupervisorAssignment.objects.filter(is_active=True)
    if show == 'unassigned':
        students = students.exclude(pk__in=active.values('student'))
    elif show == 'assigned':
        students = students.filter(pk__in=active.values('student'))
    page = paginate(request, students)
    rows = [{'student': s, 'assignment': next((a for a in s.supervisor_assignments.all() if a.is_active), None),
             'placement': current_placement(s)} for s in page.object_list]
    supervisors = UniversitySupervisorProfile.objects.filter(user__is_active=True).select_related('user', 'department')\
        .annotate(active=Count('assignments', filter=Q(assignments__is_active=True)))
    return render(request, 'profiles/assignments.html', {
        'filter_form': form, 'page_obj': page, 'rows': rows, 'supervisors': supervisors, 'show': show,
    })


@role_required(ADMIN)
def assignment_edit(request, student_pk):
    student = get_object_or_404(StudentProfile.objects.select_related('user', 'department'), pk=student_pk)
    current = student.supervisor_assignments.filter(is_active=True).first()
    initial = {}
    placement = current_placement(student)
    if current:
        initial = {'university_supervisor': current.university_supervisor, 'company_supervisor': current.company_supervisor}
    elif placement and placement.internship.posted_by_id:
        initial = {'company_supervisor': placement.internship.posted_by}  # Q9: pre-fill the selecting supervisor
    form = AssignmentForm(request.POST or None, student=student, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            services.assign_supervisors(actor=request.user, student=student,
                                        university_supervisor=form.cleaned_data['university_supervisor'],
                                        company_supervisor=form.cleaned_data['company_supervisor'], request=request)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, f'Supervisors saved for {student.user.get_full_name()}.')
            return redirect('profiles:assignments')
    return render(request, 'profiles/assignment_form.html', {
        'student': student, 'form': form, 'current': current, 'placement': placement,
        'suggestions': suggest_allocation(student) if request.GET.get('suggest') else None,
    })


@role_required(ADMIN)
@require_POST
def assignment_end(request, pk):
    assignment = get_object_or_404(SupervisorAssignment, pk=pk)
    try:
        services.end_assignment(actor=request.user, assignment=assignment, request=request)
        messages.success(request, 'The assignment was ended.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('profiles:assignments')


@role_required(ADMIN)
def supervisor_limits(request):
    supervisors = UniversitySupervisorProfile.objects.filter(user__is_active=True).select_related('user', 'department')\
        .annotate(active=Count('assignments', filter=Q(assignments__is_active=True))).order_by('department__name')
    return render(request, 'profiles/supervisor_limits.html', {'supervisors': supervisors})


@role_required(ADMIN)
@require_POST
def supervisor_limit_update(request, pk):
    supervisor = get_object_or_404(UniversitySupervisorProfile, pk=pk)
    form = MaxStudentsForm(request.POST)
    if not form.is_valid():
        messages.warning(request, 'Enter a limit between 1 and 200.')
    else:
        try:
            supervisor = services.set_max_students(actor=request.user, supervisor=supervisor,
                                      max_students=form.cleaned_data['max_students'], request=request)
            messages.success(request, f'Limit for {supervisor} set to {supervisor.max_students}.')
        except ValidationError as exc:
            messages.warning(request, ' '.join(exc.messages))
    return redirect('profiles:supervisor_limits')

