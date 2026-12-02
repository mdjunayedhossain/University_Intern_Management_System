"""Tasks (supervisor), submissions (student), reviews (both supervisors) and AI helpers."""

import json
from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db.models import Count, Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import (
    ADMIN,
    COMPANY_SUPERVISOR,
    STUDENT,
    UNIVERSITY_SUPERVISOR,
    role_required,
)
from apps.core import ai
from apps.core.forms import DateTimeInput, StyledFormMixin, apply_model_validation
from apps.core.models import AISummary
from apps.internships.models import Placement
from apps.internships.selectors import placements_for_user

from . import services
from .models import Task, TaskReview, TaskSubmission


# --- Forms -------------------------------------------------------------------------------------------------------

class TaskForm(StyledFormMixin, forms.Form):
    students = forms.ModelMultipleChoiceField(queryset=Placement.objects.none(), widget=forms.CheckboxSelectMultiple,
                                              help_text='The same task is created for each selected student.')
    title = forms.CharField(max_length=200)
    instructions = forms.CharField(widget=forms.Textarea(attrs={'rows': 5}), required=False)
    deadline = forms.DateTimeField(widget=DateTimeInput(), help_text='Your local time.')

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['students'].queryset = placements_for_user(user).filter(status=Placement.Status.ACTIVE)
        self.fields['students'].label_from_instance = lambda p: f'{p.student.user.get_full_name()} ({p.student.student_id})'


class SubmissionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TaskSubmission
        fields = ['task', 'description', 'file']
        widgets = {'description': forms.Textarea(attrs={'rows': 6, 'placeholder': 'What did you work on? What is done, what is next?'})}
        labels = {'task': 'Task', 'file': 'File (optional)'}

    def __init__(self, *args, placement=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['task'].queryset = placement.tasks.all() if placement else Task.objects.none()
        self.fields['task'].required = False
        self.fields['task'].empty_label = 'Daily log (no task)'


class ReviewForm(StyledFormMixin, forms.Form):
    rating = forms.ChoiceField(choices=[('', 'No rating')] + list(TaskReview.Rating.choices), required=False)
    comments = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}), required=False)
    comments_ai_assisted = forms.BooleanField(required=False, widget=forms.HiddenInput(attrs={'id': 'id_comments_ai_assisted'}))

    def __init__(self, *args, kind=None, **kwargs):
        super().__init__(*args, **kwargs)
        rating, comments = self.fields['rating'], self.fields['comments']
        if kind == TaskReview.ReviewerKind.UNIVERSITY:  # USV-SR3.2: the university supervisor must rate
            rating.required = True
            rating.choices = [('', 'Choose a rating')] + list(TaskReview.Rating.choices)
        elif kind == TaskReview.ReviewerKind.COMPANY:  # CSV-SR3.1: the company supervisor must comment
            comments.required = True
        for field in (rating, comments):
            field.widget.is_required = field.required


class SummaryForm(StyledFormMixin, forms.Form):
    start = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))


# --- Scoping -----------------------------------------------------------------------------------------------------

def submissions_for_user(user):
    qs = TaskSubmission.objects.select_related('placement__student__user', 'placement__internship__company', 'task')
    if user.is_uims_admin:
        return qs
    return qs.filter(placement__in=placements_for_user(user))


def tasks_for_user(user):
    return Task.objects.filter(placement__in=placements_for_user(user)).select_related('placement__student__user')


# --- University supervisor --------------------------------------------------------------------------------------

@role_required(UNIVERSITY_SUPERVISOR)
def supervisor_tasks(request):
    tasks = tasks_for_user(request.user).annotate(
        submission_count=Count('submissions'),
        reviewed=Exists(TaskReview.objects.filter(submission__task=OuterRef('pk'), reviewer=request.user)),
    ).order_by('-deadline')
    return render(request, 'tasks/supervisor_tasks.html', {'tasks': tasks[:100], 'now': timezone.now()})


@role_required(UNIVERSITY_SUPERVISOR)
def task_create(request):
    form = TaskForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        try:
            tasks = services.assign_task(actor=request.user, placements=list(c['students']), title=c['title'],
                                         instructions=c['instructions'], deadline=c['deadline'])
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, f'Task assigned to {len(tasks)} student{"s" if len(tasks) != 1 else ""}. They were notified.')
            return redirect('tasks:supervisor_tasks')
    return render(request, 'tasks/task_form.html', {'form': form})


# --- Student -----------------------------------------------------------------------------------------------------

@role_required(STUDENT)
def student_tasks(request):
    placement = placements_for_user(request.user).filter(status__in=Placement.ONGOING).first() \
        or placements_for_user(request.user).first()
    now = timezone.now()
    rows = []
    if placement:
        for task in placement.tasks.prefetch_related('submissions').order_by('deadline'):
            subs = list(task.submissions.all())
            if subs:
                state, label = ('LATE', 'Submitted late') if any(s.is_late for s in subs) else ('SUBMITTED', 'Submitted')
            elif task.deadline < now:
                state, label = 'OVERDUE', 'Overdue'
            elif task.deadline < now + timedelta(days=2):
                state, label = 'DUE SOON', 'Due soon'
            else:
                state, label = 'PENDING', 'Upcoming'
            rows.append({'task': task, 'submissions': subs, 'state': state, 'label': label})
    logs = placement.submissions.filter(task__isnull=True).prefetch_related('reviews')[:20] if placement else []
    return render(request, 'tasks/student_tasks.html', {'placement': placement, 'rows': rows, 'logs': logs, 'now': now})


@role_required(STUDENT)
def submission_create(request):
    placement = placements_for_user(request.user).filter(status=Placement.Status.ACTIVE).first()
    if placement is None:
        messages.warning(request, 'You need an active internship to submit work.')
        return redirect('tasks:student_tasks')
    initial = {}
    task_id = request.GET.get('task')
    if task_id and task_id.isdigit():
        initial['task'] = placement.tasks.filter(pk=task_id).first()
    form = SubmissionForm(request.POST or None, request.FILES or None, placement=placement, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            submission = services.submit_work(actor=request.user, task=form.cleaned_data['task'],
                                              description=form.cleaned_data['description'],
                                              file=form.cleaned_data.get('file'))
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            if submission.is_late:
                messages.warning(request, 'Submitted after the deadline, so it is marked as late.')
            else:
                messages.success(request, 'Work submitted. Your supervisors were notified.')
            return redirect('tasks:submission_detail', pk=submission.pk)
    return render(request, 'tasks/submission_form.html', {'form': form, 'placement': placement})


# --- Shared ------------------------------------------------------------------------------------------------------

@role_required(STUDENT, UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR, ADMIN)
def submission_detail(request, pk):
    submission = get_object_or_404(submissions_for_user(request.user), pk=pk)
    reviews = submission.reviews.select_related('reviewer')
    kind = services.reviewer_kind_for(request.user, submission)
    my_review = reviews.filter(reviewer=request.user).first()
    form = None
    if kind:
        form = ReviewForm(initial={'rating': getattr(my_review, 'rating', ''), 'comments': getattr(my_review, 'comments', '')},
                          kind=kind)
    return render(request, 'tasks/submission_detail.html', {
        'submission': submission, 'reviews': reviews, 'reviewer_kind': kind, 'my_review': my_review, 'form': form,
        'ai_enabled': ai.text_features_enabled(),
        'closed': submission.placement.status in (Placement.Status.COMPLETED, Placement.Status.TERMINATED),
    })


@role_required(UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)
@require_POST
def submission_review(request, pk):
    submission = get_object_or_404(submissions_for_user(request.user), pk=pk)
    form = ReviewForm(request.POST, kind=services.reviewer_kind_for(request.user, submission))
    if not form.is_valid():
        messages.warning(request, ' '.join(e for errors in form.errors.values() for e in errors))
    else:
        c = form.cleaned_data
        try:
            services.review_submission(actor=request.user, submission=submission, rating=c['rating'],
                                       comments=c['comments'], ai_assisted=c['comments_ai_assisted'])
            messages.success(request, 'Review saved. The student can see it now.')
        except ValidationError as exc:
            messages.warning(request, ' '.join(exc.messages))
    return redirect('tasks:submission_detail', pk=pk)


@role_required(UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)
def review_queue(request):
    mine = TaskReview.objects.filter(submission=OuterRef('pk'), reviewer=request.user)
    qs = submissions_for_user(request.user).filter(placement__status__in=Placement.ONGOING)\
        .annotate(reviewed_by_me=Exists(mine))
    show = request.GET.get('show', 'waiting')
    if show == 'waiting':
        qs = qs.filter(reviewed_by_me=False)
    return render(request, 'tasks/review_queue.html', {'submissions': qs.order_by('submitted_at' if show == 'waiting' else '-submitted_at')[:100],
                                                       'show': show})


@role_required(COMPANY_SUPERVISOR, UNIVERSITY_SUPERVISOR)
@require_POST
def api_draft_comment(request, pk):
    """AI draft of a review comment (CSV-FR9). Fills the field only; never saved automatically (NF5)."""
    submission = get_object_or_404(submissions_for_user(request.user), pk=pk)
    try:
        payload = json.loads(request.body or '{}')
        ai.take_user_quota(request.user)
        data = ai.draft_review_comment(submission_text=submission.description, rating=payload.get('rating', ''))
    except ai.AIUnavailable as exc:
        status = 429 if 'AI requests for this hour' in str(exc) else 503
        return JsonResponse({'ok': False, 'error': str(exc)}, status=status)
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Invalid request.'}, status=400)
    return JsonResponse({'ok': True, 'data': data})


@role_required(UNIVERSITY_SUPERVISOR, ADMIN)
def placement_summary(request, placement_pk):
    """AI summary of a student's submissions over a period (USV-SR3.3, USV-FR6)."""
    placement = get_object_or_404(placements_for_user(request.user), pk=placement_pk)
    today = timezone.localdate()
    form = SummaryForm(request.POST or None, initial={'start': max(placement.start_date, today - timedelta(days=7)), 'end': today})
    if request.method == 'POST' and form.is_valid():
        start, end = form.cleaned_data['start'], form.cleaned_data['end']
        if end < start:
            form.add_error('end', 'The end date must be on or after the start date.')
        else:
            try:
                ai.take_user_quota(request.user)
                services.create_submission_summary(actor=request.user, placement=placement, start=start, end=end)
                messages.success(request, 'AI summary created. Check it before relying on it.')
                return redirect('tasks:placement_summary', placement_pk=placement.pk)
            except ai.AIUnavailable as exc:
                messages.warning(request, str(exc))
    summaries = AISummary.objects.filter(content_type=ContentType.objects.get_for_model(Placement),
                                         object_id=placement.pk).select_related('requested_by')[:10]
    submissions = placement.submissions.select_related('task').order_by('-submitted_at')[:30]
    return render(request, 'tasks/placement_summary.html', {'placement': placement, 'form': form, 'summaries': summaries,
                                                             'submissions': submissions, 'ai_enabled': ai.text_features_enabled()})

