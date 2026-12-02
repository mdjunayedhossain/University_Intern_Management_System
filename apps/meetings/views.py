"""Meeting list/detail/actions and calendar with JSON feed (STU-SR5.1–5.4, USV-SR5.1–5.2)."""

from datetime import datetime, time, timedelta

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.accounts.permissions import COMPANY_SUPERVISOR, STUDENT, UNIVERSITY_SUPERVISOR, approved_required, role_required
from apps.core.forms import DateTimeInput, StyledFormMixin, apply_model_validation
from apps.profiles.access import students_visible_to

from . import services
from .models import CalendarEvent, Meeting, MeetingRequest

SUPERVISORS = (UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)


class RequestForm(StyledFormMixin, forms.Form):
    supervisor = forms.ChoiceField(label='Supervisor')
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'Explain the problem or what you want to discuss'}))
    preferred_time = forms.DateTimeField(required=False, widget=DateTimeInput(), label='Preferred time (optional)')

    def __init__(self, *args, supervisors=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.supervisor_map = {str(u.pk): u for u in supervisors}
        self.fields['supervisor'].choices = [
            (str(u.pk), f'{u.get_full_name()} ({u.get_role_display()})') for u in supervisors]


class ScheduleForm(StyledFormMixin, forms.Form):
    student = forms.ModelChoiceField(queryset=None)
    title = forms.CharField(max_length=200, initial='Internship check-in')
    scheduled_at = forms.DateTimeField(widget=DateTimeInput(), label='Date and time')
    duration_minutes = forms.IntegerField(min_value=10, max_value=240, initial=30, label='Duration (minutes)')
    platform = forms.ChoiceField(choices=Meeting.Platform.choices)
    join_link = forms.URLField(label='Meeting link', assume_scheme='https',
                               help_text='Create the meeting in Zoom or Google Meet and paste the https:// link here.')
    agenda = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)
    col_classes = {'scheduled_at': 'col-md-6', 'duration_minutes': 'col-md-3', 'platform': 'col-md-3'}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['student'].queryset = students_visible_to(user)
        self.fields['student'].label_from_instance = lambda s: f'{s.user.get_full_name()} ({s.student_id})'


class RescheduleForm(StyledFormMixin, forms.Form):
    scheduled_at = forms.DateTimeField(widget=DateTimeInput(), label='New date and time')
    join_link = forms.URLField(required=False, assume_scheme='https', label='New link (optional)')


def meetings_for_user(user):
    qs = Meeting.objects.select_related('student__user', 'organizer')
    if user.is_student:
        return qs.filter(student__user=user)
    if user.is_uims_admin:
        return qs
    return qs.filter(Q(organizer=user) | Q(student__in=students_visible_to(user))).distinct()


@role_required(STUDENT, UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)
def meeting_list(request):
    user = request.user
    meetings = meetings_for_user(user)
    if user.is_student:
        requests_qs = MeetingRequest.objects.filter(student__user=user).select_related('supervisor')
    else:
        requests_qs = MeetingRequest.objects.filter(supervisor=user).select_related('student__user')
    now = timezone.now()
    return render(request, 'meetings/meeting_list.html', {
        'upcoming': meetings.filter(scheduled_at__gte=now - timedelta(hours=2)).exclude(status=Meeting.Status.CANCELLED).order_by('scheduled_at'),
        'past': meetings.filter(Q(scheduled_at__lt=now - timedelta(hours=2)) | Q(status=Meeting.Status.CANCELLED)).order_by('-scheduled_at')[:20],
        'pending_requests': requests_qs.filter(status=MeetingRequest.Status.PENDING),
        'other_requests': requests_qs.exclude(status=MeetingRequest.Status.PENDING)[:10],
    })


@role_required(STUDENT)
def request_create(request):
    student = request.user.student_profile
    supervisors = services.supervisors_of(student)
    form = RequestForm(request.POST or None, supervisors=supervisors)
    if request.method == 'POST' and form.is_valid():
        try:
            services.request_meeting(actor=request.user, supervisor=form.supervisor_map[form.cleaned_data['supervisor']],
                                     reason=form.cleaned_data['reason'], preferred_time=form.cleaned_data['preferred_time'])
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Meeting request sent. You will be notified when the time is fixed.')
            return redirect('meetings:meeting_list')
    return render(request, 'meetings/request_form.html', {'form': form, 'has_supervisors': bool(supervisors)})


@role_required(STUDENT)
@require_POST
def request_cancel(request, pk):
    req = get_object_or_404(MeetingRequest, pk=pk, student__user=request.user)
    try:
        services.cancel_request(actor=request.user, meeting_request=req)
        messages.success(request, 'Meeting request cancelled.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('meetings:meeting_list')


@role_required(*SUPERVISORS)
def schedule(request):
    req = None
    initial = {}
    if request.GET.get('request', '').isdigit():
        req = get_object_or_404(MeetingRequest, pk=request.GET['request'], supervisor=request.user,
                                status=MeetingRequest.Status.PENDING)
        initial = {'student': req.student, 'scheduled_at': req.preferred_time and timezone.localtime(req.preferred_time),
                   'agenda': req.reason}
    from apps.core.site import site_settings
    initial = {'duration_minutes': site_settings().default_meeting_minutes, **(initial or {})}
    form = ScheduleForm(request.POST or None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        try:
            meeting = services.schedule_meeting(
                actor=request.user, student=c['student'], title=c['title'], scheduled_at=c['scheduled_at'],
                platform=c['platform'], join_link=c['join_link'], duration_minutes=c['duration_minutes'],
                agenda=c['agenda'], meeting_request=req)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Meeting fixed. The student was notified and it is on both calendars.')
            return redirect('meetings:meeting_detail', pk=meeting.pk)
    return render(request, 'meetings/schedule_form.html', {'form': form, 'meeting_request': req})


@role_required(*SUPERVISORS)
@require_POST
def request_decline(request, pk):
    req = get_object_or_404(MeetingRequest, pk=pk, supervisor=request.user)
    try:
        services.decline_request(actor=request.user, meeting_request=req, note=request.POST.get('note', '')[:500])
        messages.success(request, 'Request declined. The student was notified.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('meetings:meeting_list')


@approved_required
def meeting_detail(request, pk):
    meeting = get_object_or_404(meetings_for_user(request.user), pk=pk)
    return render(request, 'meetings/meeting_detail.html', {
        'meeting': meeting, 'is_organizer': meeting.organizer_id == request.user.pk,
        'is_student': meeting.student.user_id == request.user.pk, 'reschedule_form': RescheduleForm(),
    })


@role_required(STUDENT, *SUPERVISORS)
@require_POST
def meeting_action(request, pk, action):
    meeting = get_object_or_404(meetings_for_user(request.user), pk=pk)
    try:
        if action in ('accept', 'new-time'):
            services.respond(actor=request.user, meeting=meeting, accept=action == 'accept',
                             note=request.POST.get('note', '')[:1000])
            messages.success(request, 'Meeting confirmed.' if action == 'accept' else 'Your supervisor was asked for a new time.')
        elif action == 'reschedule':
            form = RescheduleForm(request.POST)
            if not form.is_valid():
                raise ValidationError('Enter a valid new date and time.')
            services.reschedule(actor=request.user, meeting=meeting, scheduled_at=form.cleaned_data['scheduled_at'],
                                join_link=form.cleaned_data['join_link'])
            messages.success(request, 'New time sent to the student.')
        elif action in ('complete', 'cancel'):
            services.close_meeting(actor=request.user, meeting=meeting,
                                   status=Meeting.Status.COMPLETED if action == 'complete' else Meeting.Status.CANCELLED)
            messages.success(request, 'Meeting updated.')
        else:
            raise ValidationError('Unknown action.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('meetings:meeting_detail', pk=pk)


@approved_required
def calendar(request):
    return render(request, 'meetings/calendar.html')


@approved_required
def api_events(request):
    """Calendar feed: only the user's own events (meetings and deadlines) in [start, end)."""
    start = parse_date(request.GET.get('start', '') or '') or timezone.localdate().replace(day=1)
    end = parse_date(request.GET.get('end', '') or '') or start + timedelta(days=42)
    if (end - start).days > 120:
        return JsonResponse({'ok': False, 'error': 'Date range too large.'}, status=400)
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start, time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end, time.min), tz)
    events = CalendarEvent.objects.filter(owner=request.user, start_at__gte=start_dt, start_at__lt=end_dt)\
        .select_related('meeting', 'task')
    data = []
    for e in events:
        if e.meeting_id:
            url = reverse('meetings:meeting_detail', args=[e.meeting_id])
            status = e.meeting.get_status_display()
        elif e.task_id and request.user.is_student:
            url = reverse('tasks:student_tasks')
            status = ''
        elif e.task_id:
            url = reverse('tasks:supervisor_tasks')
            status = ''
        else:
            url, status = '', ''
        data.append({'id': e.pk, 'title': e.title, 'type': e.event_type, 'start': timezone.localtime(e.start_at).isoformat(),
                     'end': timezone.localtime(e.end_at).isoformat() if e.end_at else None, 'url': url, 'status': status})
    return JsonResponse({'ok': True, 'data': data})
