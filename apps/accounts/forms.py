"""Registration, login and admin user-management forms (STU-SR1.1, USV-SR1.1, CSV-SR1.1, ADM-UR2)."""

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm

from apps.core.forms import StyledFormMixin

from .backends import login_block_reason
from .models import Department, User


class LoginForm(StyledFormMixin, AuthenticationForm):
    """Username or email + password, with a specific message for unapproved accounts (BR1)."""

    username = forms.CharField(label='Username or email', max_length=254,
                               widget=forms.TextInput(attrs={'autofocus': True, 'autocomplete': 'username'}))

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        if username and password:
            lookup = {'email__iexact': username} if '@' in username else {'username__iexact': username}
            candidate = User.objects.filter(**lookup).first()
            if candidate and candidate.check_password(password):
                reason = login_block_reason(candidate)
                if reason:
                    raise forms.ValidationError(reason, code='not_approved')
        return super().clean()


class BaseRegistrationForm(StyledFormMixin, forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    username = forms.CharField(max_length=150, help_text='Letters, digits and @ . + - _ only.')
    phone = forms.CharField(max_length=20, required=False)
    password1 = forms.CharField(label='Password', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                                help_text='At least 8 characters; not only numbers.')
    password2 = forms.CharField(label='Confirm password', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    col_classes = {'first_name': 'col-md-6', 'last_name': 'col-md-6', 'email': 'col-md-6', 'username': 'col-md-6',
                   'password1': 'col-md-6', 'password2': 'col-md-6'}

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        User.username_validator(username)
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('This username is already taken.')
        return username

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('password1'), cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'The two passwords do not match.')
        elif p1:
            probe = User(username=cleaned.get('username', ''), email=cleaned.get('email', ''),
                         first_name=cleaned.get('first_name', ''), last_name=cleaned.get('last_name', ''))
            try:
                password_validation.validate_password(p1, probe)
            except forms.ValidationError as exc:
                self.add_error('password1', exc)
        return cleaned

    def user_data(self):
        c = self.cleaned_data
        return {k: c[k] for k in ('first_name', 'last_name', 'email', 'username', 'phone')} | {'password': c['password1']}


def active_departments():
    return Department.objects.filter(is_active=True)


class StudentRegistrationForm(BaseRegistrationForm):
    student_id = forms.CharField(label='Student ID', max_length=30)
    department = forms.ModelChoiceField(queryset=Department.objects.none())
    batch = forms.CharField(max_length=20, required=False, help_text='e.g. Spring 2024')
    col_classes = BaseRegistrationForm.col_classes | {'student_id': 'col-md-4', 'department': 'col-md-4', 'batch': 'col-md-4'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = active_departments()

    def clean_student_id(self):
        from apps.profiles.models import StudentProfile
        sid = self.cleaned_data['student_id'].strip().upper()
        if StudentProfile.objects.filter(student_id__iexact=sid).exists():
            raise forms.ValidationError('This student ID is already registered.')
        return sid


class UniversitySupervisorRegistrationForm(BaseRegistrationForm):
    department = forms.ModelChoiceField(queryset=Department.objects.none())
    designation = forms.CharField(max_length=80, required=False, help_text='e.g. Lecturer, Assistant Professor')
    col_classes = BaseRegistrationForm.col_classes | {'department': 'col-md-6', 'designation': 'col-md-6'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = active_departments()


class CompanySupervisorRegistrationForm(BaseRegistrationForm):
    """Personal details + a new company, or an existing approved company (Q18)."""

    designation = forms.CharField(max_length=80, required=False)
    existing_company = forms.ModelChoiceField(
        queryset=None, required=False, label='Join an existing company',
        help_text='Choose your company if it is already on UIMS. Otherwise fill in the new company details below.',
    )
    company_name = forms.CharField(max_length=150, required=False, label='New company name')
    company_industry = forms.CharField(max_length=100, required=False, label='Industry')
    company_website = forms.URLField(required=False, label='Website', assume_scheme='https')
    company_address = forms.CharField(max_length=255, required=False, label='Address')
    company_description = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False, label='About the company')
    col_classes = BaseRegistrationForm.col_classes | {
        'company_name': 'col-md-6', 'company_industry': 'col-md-6', 'company_website': 'col-md-6',
        'company_address': 'col-md-6',
    }

    def __init__(self, *args, **kwargs):
        from apps.profiles.models import Company
        super().__init__(*args, **kwargs)
        self.fields['existing_company'].queryset = Company.objects.filter(access_status=Company.AccessStatus.APPROVED)

    def clean(self):
        from apps.profiles.models import Company
        cleaned = super().clean()
        existing = cleaned.get('existing_company')
        name = (cleaned.get('company_name') or '').strip()
        if existing and name:
            self.add_error('company_name', 'Choose an existing company or enter a new one, not both.')
        elif not existing and not name:
            self.add_error('company_name', 'Enter your company name, or choose an existing company.')
        elif name and Company.objects.filter(name__iexact=name).exists():
            self.add_error('company_name', 'This company is already registered. Choose it from the list instead.')
        return cleaned


class UserFilterForm(StyledFormMixin, forms.Form):
    q = forms.CharField(required=False, label='Search', widget=forms.TextInput(attrs={'placeholder': 'Name, email or ID'}))
    role = forms.ChoiceField(required=False, choices=[('', 'All roles')] + list(User.Role.choices))
    status = forms.ChoiceField(required=False, choices=[('', 'All statuses')] + list(User.ApprovalStatus.choices)
                               + [('DEACTIVATED', 'Deleted (deactivated)')])
    department = forms.ModelChoiceField(required=False, queryset=Department.objects.all(), empty_label='All departments')


class RemarkForm(StyledFormMixin, forms.Form):
    remark = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={'rows': 2}),
                             label='Remark (optional, sent to the user)')


class ChangeRoleForm(StyledFormMixin, forms.Form):
    """Q19: role change only for users without role-specific records; the new profile is created here."""

    role = forms.ChoiceField(choices=User.Role.choices, label='New role')
    department = forms.ModelChoiceField(queryset=Department.objects.filter(is_active=True), required=False,
                                        help_text='Required for students and university supervisors.')
    student_id = forms.CharField(max_length=30, required=False, label='Student ID', help_text='Required for students.')
    company = forms.ModelChoiceField(queryset=None, required=False, help_text='Required for company supervisors.')

    def __init__(self, *args, **kwargs):
        from apps.profiles.models import Company
        super().__init__(*args, **kwargs)
        self.fields['company'].queryset = Company.objects.all()

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get('role')
        if role in (User.Role.STUDENT, User.Role.UNIVERSITY_SUPERVISOR) and not cleaned.get('department'):
            self.add_error('department', 'Choose a department for this role.')
        if role == User.Role.STUDENT and not (cleaned.get('student_id') or '').strip():
            self.add_error('student_id', 'Enter the student ID.')
        if role == User.Role.COMPANY_SUPERVISOR and not cleaned.get('company'):
            self.add_error('company', 'Choose the company.')
        return cleaned


class DepartmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name', 'code', 'is_active']
        help_texts = {'code': 'Short code shown next to names, e.g. CSE. Saved in capitals.'}

    def _unique_ci(self, field, value):
        clash = Department.objects.filter(**{f'{field}__iexact': value}).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(f'A department with this {field} already exists ({clash.first()}).')
        return value

    def clean_name(self):
        return self._unique_ci('name', ' '.join(self.cleaned_data['name'].split()))

    def clean_code(self):
        return self._unique_ci('code', self.cleaned_data['code'].strip().upper())


class ForgotPasswordForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(label='Your account email', widget=forms.EmailInput(attrs={'autocomplete': 'email', 'autofocus': True}))


class CodeAndNewPasswordForm(StyledFormMixin, forms.Form):
    """6-digit email code + new password (validated with the project's password rules)."""

    code = forms.CharField(label='Verification code', max_length=6, min_length=6,
                           widget=forms.TextInput(attrs={'inputmode': 'numeric', 'autocomplete': 'one-time-code',
                                                         'pattern': '[0-9]{6}', 'placeholder': '6-digit code'}))
    new_password1 = forms.CharField(label='New password', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                                    help_text='At least 8 characters; not only numbers; not similar to your name or email.')
    new_password2 = forms.CharField(label='Confirm new password', widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = self.cleaned_data['code'].strip()
        if not code.isdigit():
            raise forms.ValidationError('Enter the 6 digits from the email.')
        return code

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get('new_password1'), cleaned.get('new_password2')
        if p1 and p2 and p1 != p2:
            self.add_error('new_password2', 'The two passwords do not match.')
        elif p1:
            try:
                password_validation.validate_password(p1, self.user)
            except forms.ValidationError as exc:
                self.add_error('new_password1', exc)
        return cleaned
