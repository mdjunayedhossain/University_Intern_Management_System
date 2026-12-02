"""Registration, login/logout and admin user management views."""

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.forms import apply_model_validation
from apps.core.utils import safe_redirect
from apps.profiles import services as profile_services
from apps.reports.models import AuditEvent

from . import services
from .forms import (
    ChangeRoleForm,
    CodeAndNewPasswordForm,
    ForgotPasswordForm,
    CompanySupervisorRegistrationForm,
    DepartmentForm,
    LoginForm,
    RemarkForm,
    StudentRegistrationForm,
    UniversitySupervisorRegistrationForm,
    UserFilterForm,
)
from .models import Department, User
from .permissions import ADMIN, role_required

REGISTRATION_FLAGS = {
    'student': 'student_registration_open',
    'university-supervisor': 'supervisor_registration_open',
    'company-supervisor': 'company_registration_open',
}


def registration_open(role):
    from apps.core.site import site_settings
    return getattr(site_settings(), REGISTRATION_FLAGS[role])


REGISTRATION = {
    'student': (StudentRegistrationForm, 'Student', 'Find internships, submit work and track your progress.'),
    'university-supervisor': (UniversitySupervisorRegistrationForm, 'University Supervisor',
                              'Guide assigned students, review proposals and grade performance.'),
    'company-supervisor': (CompanySupervisorRegistrationForm, 'Company Supervisor',
                           'Post internships, select interns and evaluate their work.'),
}


def register_choice(request):
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    roles = {slug: (*info, registration_open(slug)) for slug, info in REGISTRATION.items()}
    return render(request, 'accounts/register_choice.html', {'roles': roles})


def register(request, role):
    if request.user.is_authenticated:
        return redirect('core:dashboard')
    if role not in REGISTRATION:
        raise Http404
    form_class, role_label, role_text = REGISTRATION[role]
    if not registration_open(role):
        messages.warning(request, f'Registration for {role_label} accounts is closed at the moment.')
        return redirect('accounts:register')
    form = form_class(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        try:
            if role == 'student':
                profile_services.register_student(data=form.user_data(), student_id=c['student_id'],
                                                  department=c['department'], batch=c['batch'])
            elif role == 'university-supervisor':
                profile_services.register_university_supervisor(data=form.user_data(), department=c['department'],
                                                                designation=c['designation'])
            else:
                company_data = None
                if not c['existing_company']:
                    company_data = {'name': c['company_name'].strip(), 'industry': c['company_industry'],
                                    'website': c['company_website'], 'address': c['company_address'],
                                    'description': c['company_description']}
                profile_services.register_company_supervisor(
                    data=form.user_data(), designation=c['designation'], existing_company=c['existing_company'],
                    company_data=company_data)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            request.session['registered_role'] = role_label
            return redirect('accounts:pending')
    return render(request, 'accounts/register_form.html',
                  {'form': form, 'role': role, 'role_label': role_label, 'role_text': role_text})


def registration_pending(request):
    return render(request, 'accounts/pending.html', {'role_label': request.session.pop('registered_role', '')})


class UIMSLoginView(auth_views.LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True


class UIMSLogoutView(auth_views.LogoutView):
    http_method_names = ['post', 'options']


# --- Forgot password with an emailed code (FB-006) -----------------------------------------------------------

GENERIC_SENT = 'If an account exists for that email, we sent a 6-digit code. It expires in 10 minutes.'


def mask_email(email):
    name, _, domain = (email or '').partition('@')
    return f'{name[:2]}{"•" * max(len(name) - 2, 1)}@{domain}' if domain else ''


def forgot_password(request):
    """Step 1: the user gives their email; a code is emailed. Same answer whether or not the account exists."""
    from .verification import issue_code
    form = ForgotPasswordForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email'].strip().lower()
        request.session['reset_email'] = email
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            try:
                _sent, dev_code = issue_code(user, 'PASSWORD_RESET')
                if dev_code:
                    messages.warning(request, f'Development mode: this demo address cannot receive email. Your code is {dev_code}.')
            except ValidationError as exc:
                messages.warning(request, ' '.join(exc.messages))
                return redirect('accounts:reset_password')
        messages.success(request, GENERIC_SENT)
        return redirect('accounts:reset_password')
    return render(request, 'accounts/forgot_password.html', {'form': form})


def reset_password(request):
    """Step 2: code + new password."""
    from .verification import use_code
    email = request.session.get('reset_email')
    if not email:
        return redirect('accounts:forgot_password')
    user = User.objects.filter(email__iexact=email, is_active=True).first()
    form = CodeAndNewPasswordForm(request.POST or None, user=user)
    if request.method == 'POST' and form.is_valid():
        try:
            if user is None:
                raise ValidationError('The code is wrong or has expired. Ask for a new code.')
            use_code(user, 'PASSWORD_RESET', form.cleaned_data['code'])
        except ValidationError as exc:
            form.add_error('code', exc.messages[0])
        else:
            user.set_password(form.cleaned_data['new_password1'])
            user.save(update_fields=['password'])
            from apps.reports.services import record_audit
            record_audit(user, 'PASSWORD_RESET', user, request=request)
            request.session.pop('reset_email', None)
            messages.success(request, 'Your password was changed. You can log in now.')
            return redirect('accounts:login')
    return render(request, 'accounts/reset_password.html', {'form': form, 'masked_email': mask_email(email)})


# --- Admin: users (ADM-UR2) ---------------------------------------------------------------------------------------

@role_required(ADMIN)
def user_list(request):
    form = UserFilterForm(request.GET or None)
    users = User.objects.select_related('student_profile__department', 'university_supervisor_profile__department',
                                        'company_supervisor_profile__company').order_by('-date_joined')
    status = ''
    if form.is_valid():
        c = form.cleaned_data
        status = c['status']
        if c['q']:
            q = c['q'].strip()
            users = users.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
                                 | Q(username__icontains=q) | Q(student_profile__student_id__icontains=q))
        if c['role']:
            users = users.filter(role=c['role'])
        if c['department']:
            users = users.filter(Q(student_profile__department=c['department'])
                                 | Q(university_supervisor_profile__department=c['department']))
    if status == 'DEACTIVATED':
        users = users.filter(is_active=False)
    else:
        users = users.filter(is_active=True)
        if status:
            users = users.filter(approval_status=status)
    pending_count = User.objects.filter(is_active=True, approval_status=User.ApprovalStatus.PENDING).count()
    page = Paginator(users, 20).get_page(request.GET.get('page'))
    return render(request, 'accounts/user_list.html',
                  {'filter_form': form, 'page_obj': page, 'users': page.object_list, 'pending_count': pending_count})


@role_required(ADMIN)
def user_detail(request, pk):
    target = get_object_or_404(User.objects.select_related(
        'student_profile__department', 'university_supervisor_profile__department', 'company_supervisor_profile__company'), pk=pk)
    history = AuditEvent.objects.filter(object_type=User._meta.label, object_id=str(target.pk)).select_related('actor')[:30]
    return render(request, 'accounts/user_detail.html', {
        'target': target, 'history': history, 'remark_form': RemarkForm(),
        'role_form': ChangeRoleForm(initial={'role': target.role}),
    })


@role_required(ADMIN)
@require_POST
def user_action(request, pk, action):
    target = get_object_or_404(User, pk=pk)
    form = RemarkForm(request.POST)
    remark = form.cleaned_data['remark'] if form.is_valid() else ''
    try:
        if action == 'delete':
            services.delete_account(actor=request.user, user=target, request=request)
            messages.success(request, f'{target} was deleted (deactivated). Their history is kept.')
        else:
            target = services.change_approval(actor=request.user, user=target, action=action, remark=remark,
                                              request=request)
            state = 'active again' if action == 'reactivate' else target.get_approval_status_display().lower()
            messages.success(request, f'{target} is now {state}.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return safe_redirect(request, 'accounts:user_detail', pk=target.pk)


@role_required(ADMIN)
@require_POST
def user_change_role(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = ChangeRoleForm(request.POST)
    if form.is_valid():
        c = form.cleaned_data
        try:
            services.change_role(actor=request.user, user=target, new_role=c['role'], department=c['department'],
                                 student_id=c['student_id'] or '', company=c['company'], request=request)
            messages.success(request, f'{target} is now a {target.get_role_display()}.')
        except ValidationError as exc:
            messages.warning(request, ' '.join(exc.messages))
    else:
        messages.warning(request, 'Role not changed: ' + ' '.join(e for errs in form.errors.values() for e in errs))
    return redirect('accounts:user_detail', pk=target.pk)


# --- Admin: departments (NF12: easy to add departments) -----------------------------------------------------------

@role_required(ADMIN)
def department_list(request):
    form = DepartmentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Department {form.instance} added.')
        return redirect('accounts:department_list')
    return render(request, 'accounts/department_list.html', {'departments': Department.objects.all(), 'form': form})


@role_required(ADMIN)
def department_edit(request, pk):
    department = get_object_or_404(Department, pk=pk)
    form = DepartmentForm(request.POST or None, instance=department)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Department {department} saved.')
        return redirect('accounts:department_list')
    return render(request, 'accounts/department_form.html', {'form': form, 'department': department})
