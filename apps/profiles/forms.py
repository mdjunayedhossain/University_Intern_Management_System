"""Profile, company and assignment forms (STU-SR1.4, USV-SR1.1, CSV-SR1.1, ADM-FR5)."""

from django import forms

from apps.accounts.models import Department, User
from apps.core.forms import StyledFormMixin

from .models import Company, CompanySupervisorProfile, StudentProfile, UniversitySupervisorProfile


class UserBasicsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'phone', 'avatar']
        widgets = {'avatar': forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'})}

    col_classes = {'first_name': 'col-md-6', 'last_name': 'col-md-6', 'email': 'col-md-6', 'phone': 'col-md-6'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        self.fields['email'].help_text = 'Used for login and notification emails.'

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email



class StudentProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ['department', 'batch', 'cgpa', 'skills', 'projects', 'cv_file', 'public_profile_opt_in']
        widgets = {'skills': forms.Textarea(attrs={'rows': 2, 'placeholder': 'python, django, sql, teamwork'}),
                   'projects': forms.Textarea(attrs={'rows': 4, 'placeholder': 'Short description of projects you have built'})}
        labels = {'public_profile_opt_in': 'Show my email, phone and CGPA on the public intern page'}

    col_classes = {'department': 'col-md-5', 'batch': 'col-md-4', 'cgpa': 'col-md-3'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.filter(is_active=True)
        self.fields['cv_file'].help_text = 'PDF, DOC or DOCX. Only you, your assigned supervisors, companies you apply to and the admin can open it.'
        self.fields['cgpa'].help_text = 'Out of 4.00.'


class UniversitySupervisorProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = UniversitySupervisorProfile
        fields = ['department', 'designation']

    col_classes = {'department': 'col-md-6', 'designation': 'col-md-6'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['department'].queryset = Department.objects.filter(is_active=True)


class CompanySupervisorProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CompanySupervisorProfile
        fields = ['designation']


class CompanyForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Company
        fields = ['name', 'industry', 'website', 'address', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 4})}

    col_classes = {'name': 'col-md-6', 'industry': 'col-md-6', 'website': 'col-md-6', 'address': 'col-md-6'}


class CompanyReviewForm(StyledFormMixin, forms.Form):
    remark = forms.CharField(required=False, max_length=500, label='Remark (optional)',
                             widget=forms.TextInput(attrs={'placeholder': 'Reason or note for the company'}))


class AssignmentForm(StyledFormMixin, forms.Form):
    university_supervisor = forms.ModelChoiceField(queryset=UniversitySupervisorProfile.objects.none())
    company_supervisor = forms.ModelChoiceField(queryset=CompanySupervisorProfile.objects.none(), required=False,
                                                help_text='Supervisors of the student\'s placement company.')

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['university_supervisor'].queryset = UniversitySupervisorProfile.objects.filter(
            user__is_active=True, user__approval_status=User.ApprovalStatus.APPROVED,
        ).select_related('user', 'department')
        self.fields['university_supervisor'].label_from_instance = (
            lambda s: f'{s.user.get_full_name()} — {s.department.code} ({s.active_student_count}/{s.max_students})')
        company_qs = CompanySupervisorProfile.objects.filter(
            user__is_active=True, user__approval_status=User.ApprovalStatus.APPROVED).select_related('user', 'company')
        placement = student.placements.filter(status__in=['ACTIVE', 'ON_HOLD']).first() if student else None
        if placement:
            company_qs = company_qs.filter(company=placement.internship.company)
        self.fields['company_supervisor'].queryset = company_qs
        self.fields['company_supervisor'].label_from_instance = lambda s: f'{s.user.get_full_name()} — {s.company}'


class MaxStudentsForm(StyledFormMixin, forms.Form):
    max_students = forms.IntegerField(min_value=1, max_value=200, label='Maximum students')


class AssignmentFilterForm(StyledFormMixin, forms.Form):
    SHOW = [('unassigned', 'Without supervisor'), ('assigned', 'With supervisor'), ('all', 'All students')]
    show = forms.ChoiceField(choices=SHOW, required=False)
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False, empty_label='All departments')
    q = forms.CharField(required=False, label='Search', widget=forms.TextInput(attrs={'placeholder': 'Name or student ID'}))
