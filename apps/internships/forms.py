"""Internship post, search, applicant filter and placement status forms."""

from django import forms

from apps.accounts.models import Department
from apps.core.forms import DateInput, StyledFormMixin
from apps.core.models import Semester

from .models import Internship, Placement


class InternshipForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Internship
        fields = ['title', 'field', 'location', 'duration_weeks', 'slots', 'application_deadline', 'semester',
                  'description', 'requirements', 'text_ai_assisted']
        widgets = {
            'application_deadline': DateInput(),
            'description': forms.Textarea(attrs={'rows': 6}),
            'requirements': forms.Textarea(attrs={'rows': 5, 'placeholder': 'One requirement per line, e.g. Python, SQL, Git'}),
            'text_ai_assisted': forms.HiddenInput(attrs={'id': 'id_text_ai_assisted'}),
        }
        labels = {'duration_weeks': 'Duration (weeks)', 'slots': 'Places'}

    col_classes = {'title': 'col-md-8', 'field': 'col-md-4', 'location': 'col-md-4', 'duration_weeks': 'col-md-2',
                   'slots': 'col-md-2', 'application_deadline': 'col-md-4', 'semester': 'col-md-6'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['semester'].queryset = Semester.objects.all()
        self.fields['semester'].required = False


class InternshipSearchForm(StyledFormMixin, forms.Form):
    q = forms.CharField(required=False, label='Keyword', widget=forms.TextInput(attrs={'placeholder': 'Title, skill or company'}))
    company = forms.CharField(required=False)
    field = forms.CharField(required=False)
    location = forms.CharField(required=False)
    duration = forms.IntegerField(required=False, min_value=1, label='Duration (weeks)')

    def __init__(self, *args, choices=None, **kwargs):
        super().__init__(*args, **kwargs)
        choices = choices or {}
        for name in ('company', 'field', 'location'):
            options = [('', f'Any {name}')] + [(v, v) for v in choices.get(name, [])]
            self.fields[name] = forms.ChoiceField(required=False, choices=options, widget=forms.Select(attrs={'class': 'form-select'}))
        durations = [('', 'Any duration')] + [(str(v), f'{v} weeks') for v in choices.get('duration', [])]
        self.fields['duration'] = forms.TypedChoiceField(required=False, choices=durations, coerce=int, empty_value=None,
                                                         widget=forms.Select(attrs={'class': 'form-select'}))


class ApplicantFilterForm(StyledFormMixin, forms.Form):
    internship = forms.ModelChoiceField(queryset=Internship.objects.none(), required=False, empty_label='All posts')
    status = forms.ChoiceField(required=False, choices=[('', 'Open applications'), ('ALL', 'All statuses'),
                                                        ('APPLIED', 'Applied'), ('SHORTLISTED', 'Shortlisted'),
                                                        ('SELECTED', 'Selected'), ('REJECTED', 'Rejected'),
                                                        ('WITHDRAWN', 'Withdrawn')])
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False, empty_label='Any department')
    cgpa_min = forms.DecimalField(required=False, min_value=0, max_value=4, decimal_places=2, label='Min CGPA')
    cgpa_max = forms.DecimalField(required=False, min_value=0, max_value=4, decimal_places=2, label='Max CGPA')
    skills = forms.CharField(required=False, widget=forms.TextInput(attrs={'placeholder': 'e.g. python, react'}))
    projects = forms.CharField(required=False, label='Projects keyword')
    sort = forms.ChoiceField(required=False, choices=[('match', 'Best match first'), ('cgpa', 'Highest CGPA'),
                                                      ('recent', 'Newest first')])

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        if company is not None:
            self.fields['internship'].queryset = Internship.objects.filter(company=company)


class PlacementStatusForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(choices=[(Placement.Status.ACTIVE, 'Active'), (Placement.Status.ON_HOLD, 'On-hold'),
                                        (Placement.Status.TERMINATED, 'Terminated')])
    reason = forms.CharField(required=False, max_length=500)
