"""Grading (university supervisor), final evaluation + certificate (company), results (student), weights (admin)."""

from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import ADMIN, COMPANY_SUPERVISOR, STUDENT, UNIVERSITY_SUPERVISOR, role_required
from apps.core.forms import StyledFormMixin, apply_model_validation
from apps.core.models import Semester
from apps.core.utils import safe_redirect
from apps.internships.models import Placement
from apps.internships.selectors import placements_for_user

from . import services
from .models import FinalReport, GradingComponent

C = GradingComponent.Component


class MarksForm(StyledFormMixin, forms.Form):
    marks = forms.DecimalField(min_value=0, max_value=100, decimal_places=2, max_digits=5, label='Marks (out of 100)')
    comments = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)

    def __init__(self, *args, preview_id='', **kwargs):
        super().__init__(*args, **kwargs)
        if preview_id:
            self.fields['marks'].widget.attrs['data-grade-input'] = f'#{preview_id}'  # live BR6 preview


class FinalReportForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = FinalReport
        fields = ['report_file', 'presentation_file']
        labels = {'report_file': 'Final report (PDF, DOC, DOCX)', 'presentation_file': 'Presentation (PDF, PPT, PPTX, optional)'}


class WeightsForm(StyledFormMixin, forms.Form):
    UNIVERSITY_SUPERVISOR = forms.DecimalField(label='University Supervisor marks (%)', min_value=0, max_value=100,
                                               decimal_places=2, widget=forms.NumberInput(attrs={'data-weight-input': '', 'step': '0.01'}))
    COMPANY_SUPERVISOR = forms.DecimalField(label='Company Supervisor evaluation (%)', min_value=0, max_value=100,
                                            decimal_places=2, widget=forms.NumberInput(attrs={'data-weight-input': '', 'step': '0.01'}))
    FINAL_REPORT = forms.DecimalField(label='Final Report / Presentation (%)', min_value=0, max_value=100,
                                      decimal_places=2, widget=forms.NumberInput(attrs={'data-weight-input': '', 'step': '0.01'}))


def grade_context(placement):
    comps = services.components_for(placement)
    evaluations = {e.component.component: e for e in placement.evaluations.select_related('component', 'evaluator')}
    rows = []
    for code, label in C.choices:
        comp = comps.get(code)
        ev = evaluations.get(code)
        weighted = (ev.marks * comp.weight / Decimal('100')).quantize(Decimal('0.01')) if ev and comp else None
        rows.append({'code': code, 'label': label, 'weight': comp.weight if comp else None, 'evaluation': ev,
                     'weighted': weighted})
    return {'rows': rows, 'has_weights': len(comps) == 3, 'final_grade': getattr(placement, 'final_grade', None),
            'semester': services.semester_for(placement)}


# --- University supervisor (USV-UR4) -----------------------------------------------------------------------------

@role_required(UNIVERSITY_SUPERVISOR, ADMIN)
def grading_list(request):
    placements = placements_for_user(request.user).exclude(status=Placement.Status.TERMINATED)\
        .prefetch_related('evaluations__component').select_related('final_grade')
    rows = []
    for p in placements:
        done = {e.component.component for e in p.evaluations.all()}
        rows.append({'placement': p, 'done': done, 'count': len(done), 'final': getattr(p, 'final_grade', None)})
    return render(request, 'evaluations/grading_list.html', {'rows': rows, 'components': C.choices})


@role_required(UNIVERSITY_SUPERVISOR, ADMIN)
def grade_student(request, placement_pk):
    placement = get_object_or_404(placements_for_user(request.user), pk=placement_pk)
    forms_by_code = {}
    evaluations = {e.component.component: e for e in placement.evaluations.select_related('component')}
    for code in (C.UNIVERSITY_SUPERVISOR, C.FINAL_REPORT):
        ev = evaluations.get(code)
        initial = {'marks': ev.marks, 'comments': ev.comments} if ev else None
        data = request.POST if request.method == 'POST' and request.POST.get('component') == code else None
        forms_by_code[code] = MarksForm(data, prefix=code.lower(), initial=initial, preview_id=f'grade-{code.lower()}')
    if request.method == 'POST':
        code = request.POST.get('component')
        form = forms_by_code.get(code)
        if form is None:
            raise Http404
        if form.is_valid():
            try:
                services.save_marks(actor=request.user, placement=placement, component=code,
                                    marks=form.cleaned_data['marks'], comments=form.cleaned_data['comments'], request=request)
            except ValidationError as exc:
                apply_model_validation(form, exc)
            else:
                messages.success(request, 'Marks saved. The change is recorded in the audit trail.')
                return redirect('evaluations:grade_student', placement_pk=placement.pk)
    context = grade_context(placement)
    context.update({
        'placement': placement, 'university_form': forms_by_code[C.UNIVERSITY_SUPERVISOR],
        'report_form': forms_by_code[C.FINAL_REPORT], 'final_report': FinalReport.objects.filter(placement=placement).first(),
        'can_edit': request.user.is_university_supervisor and placement.status not in services.CLOSED,
    })
    return render(request, 'evaluations/grade_student.html', context)


@role_required(UNIVERSITY_SUPERVISOR, ADMIN)
@require_POST
def complete(request, placement_pk):
    placement = get_object_or_404(placements_for_user(request.user), pk=placement_pk)
    try:
        services.complete_placement(actor=request.user, placement=placement, request=request)
        messages.success(request, 'The internship is completed. Its records are now read-only.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return safe_redirect(request, 'evaluations:grading_list')


# --- Company supervisor (CSV-UR4) --------------------------------------------------------------------------------

@role_required(COMPANY_SUPERVISOR)
def company_evaluation(request, placement_pk):
    placement = get_object_or_404(placements_for_user(request.user), pk=placement_pk)
    ev = placement.evaluations.filter(component__component=C.COMPANY_SUPERVISOR).first()
    form = MarksForm(request.POST or None, initial={'marks': ev.marks, 'comments': ev.comments} if ev else None,
                     preview_id='grade-company_supervisor')
    if request.method == 'POST' and form.is_valid():
        try:
            services.save_marks(actor=request.user, placement=placement, component=C.COMPANY_SUPERVISOR,
                                marks=form.cleaned_data['marks'], comments=form.cleaned_data['comments'], request=request)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Final evaluation saved.')
            return redirect('evaluations:company_evaluation', placement_pk=placement.pk)
    context = grade_context(placement)
    context.update({'placement': placement, 'form': form, 'evaluation': ev,
                    'certificate': getattr(placement, 'certificate', None),
                    'closed': placement.status in services.CLOSED})
    return render(request, 'evaluations/company_evaluation.html', context)


@role_required(COMPANY_SUPERVISOR)
@require_POST
def certificate_issue(request, placement_pk):
    placement = get_object_or_404(placements_for_user(request.user), pk=placement_pk)
    try:
        cert = services.issue_certificate(actor=request.user, placement=placement, request=request)
        messages.success(request, f'Certificate {cert.certificate_no} issued. The student can download it now.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('evaluations:company_evaluation', placement_pk=placement.pk)


# --- Student (STU-FR9) -------------------------------------------------------------------------------------------

@role_required(STUDENT)
def student_result(request):
    placements = placements_for_user(request.user)
    placement = placements.filter(status__in=Placement.ONGOING).first() or placements.first()
    context = {'placement': placement}
    if placement:
        report = FinalReport.objects.filter(placement=placement).first()
        form = FinalReportForm(request.POST or None, request.FILES or None, instance=report)
        if request.method == 'POST' and form.is_valid():
            try:
                services.submit_final_report(actor=request.user, report_file=form.cleaned_data['report_file'],
                                             presentation_file=form.cleaned_data.get('presentation_file'))
            except ValidationError as exc:
                apply_model_validation(form, exc)
            else:
                messages.success(request, 'Final report uploaded. Your supervisor was notified.')
                return redirect('evaluations:student_result')
        context.update(grade_context(placement))
        context.update({'report': report, 'form': form, 'certificate': getattr(placement, 'certificate', None),
                        'closed': placement.status in services.CLOSED,
                        'task_reviews': placement.submissions.prefetch_related('reviews__reviewer').select_related('task')[:10]})
    return render(request, 'evaluations/student_result.html', context)


# --- Admin: weights (ADM-FR7) ------------------------------------------------------------------------------------

@role_required(ADMIN)
def grading_weights(request, semester_pk):
    semester = get_object_or_404(Semester, pk=semester_pk)
    current = {g.component: g.weight for g in semester.grading_components.all()}
    initial = current or {C.UNIVERSITY_SUPERVISOR: 40, C.COMPANY_SUPERVISOR: 40, C.FINAL_REPORT: 20}
    form = WeightsForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            services.set_grading_weights(actor=request.user, semester=semester, weights=dict(form.cleaned_data),
                                         request=request)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, f'Grading weights for {semester} saved.')
            return redirect('core:semester_list')
    return render(request, 'evaluations/grading_weights.html', {'form': form, 'semester': semester, 'has_weights': bool(current)})
