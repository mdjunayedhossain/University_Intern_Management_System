"""Analytics, report exports, AI report summary, audit trail and backups (admin only)."""

import json

from django import forms
from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.accounts.models import Department
from apps.accounts.permissions import ADMIN, role_required
from apps.core import ai
from apps.core.forms import StyledFormMixin
from apps.core.models import Semester
from apps.core.utils import paginate

from . import selectors, services
from .backup import run_backup
from .models import AuditEvent, BackupJob, Report


class ScopeForm(StyledFormMixin, forms.Form):
    semester = forms.ModelChoiceField(queryset=Semester.objects.all(), required=False, empty_label='All semesters')
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False, empty_label='All departments')


class ExportForm(ScopeForm):
    report_type = forms.ChoiceField(choices=Report.ReportType.choices, label='Report')
    file_format = forms.ChoiceField(choices=Report.FileFormat.choices, label='Format')


def _scope(data):
    form = ScopeForm(data or None)
    if form.is_valid():
        return form, form.cleaned_data['semester'], form.cleaned_data['department']
    return form, None, None


@role_required(ADMIN)
def analytics(request):
    form, semester, department = _scope(request.GET)
    workload = list(selectors.workload(department))
    return render(request, 'reports/analytics.html', {
        'form': form, 'stats': selectors.overview(semester, department), 'workload': workload,
        'ai_enabled': ai.text_features_enabled(), 'report_types': Report.ReportType.choices,
    })


@role_required(ADMIN)
def exports(request):
    form = ExportForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        report = services.generate_report(actor=request.user, report_type=c['report_type'], file_format=c['file_format'],
                                          semester=c['semester'], department=c['department'], request=request)
        messages.success(request, f'{report.get_report_type_display()} ({report.get_file_format_display()}) is ready to download.')
        return redirect('reports:exports')
    reports = paginate(request, Report.objects.select_related('generated_by'))
    return render(request, 'reports/exports.html', {'form': form, 'page_obj': reports, 'reports': reports.object_list})


@role_required(ADMIN)
@require_POST
def api_report_summary(request):
    """AI text summary + trends of a report (ADM-SR6.4, ADM-FR11). Labelled in the UI; nothing is saved."""
    try:
        payload = json.loads(request.body or '{}')
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Invalid request.'}, status=400)
    report_type = payload.get('report_type')
    if report_type not in Report.ReportType.values:
        return JsonResponse({'ok': False, 'error': 'Choose a report.'}, status=400)
    _, semester, department = _scope({k: payload.get(k, '') for k in ('semester', 'department')})
    headers, rows = selectors.report_rows(report_type, semester=semester, department=department)
    try:
        ai.take_user_quota(request.user)
        text = ai.summarize_report(Report.ReportType(report_type).label, rows, headers)
    except ai.AIUnavailable as exc:
        status = 429 if 'AI requests for this hour' in str(exc) else 503
        return JsonResponse({'ok': False, 'error': str(exc)}, status=status)
    return JsonResponse({'ok': True, 'data': {'summary': text, 'model': ai.current_model_name()}})


@role_required(ADMIN)
def audit_trail(request):
    """Searchable, read-only audit trail (ADM-SR7.2, NF7)."""
    qs = AuditEvent.objects.select_related('actor')
    action = request.GET.get('action', '').strip()
    actor = request.GET.get('actor', '').strip()
    obj = request.GET.get('object', '').strip()
    start = parse_date(request.GET.get('start', '') or '')
    end = parse_date(request.GET.get('end', '') or '')
    if action:
        qs = qs.filter(action=action)
    if actor:
        qs = qs.filter(Q(actor__username__icontains=actor) | Q(actor__first_name__icontains=actor)
                       | Q(actor__last_name__icontains=actor) | Q(actor__email__icontains=actor))
    if obj:
        qs = qs.filter(Q(object_type__icontains=obj) | Q(object_id=obj))
    if start:
        qs = qs.filter(created_at__date__gte=start)
    if end:
        qs = qs.filter(created_at__date__lte=end)
    page = paginate(request, qs)
    from .models import action_label
    actions = [(a, action_label(a)) for a in
               AuditEvent.objects.order_by('action').values_list('action', flat=True).distinct()]
    return render(request, 'reports/audit_trail.html', {
        'page_obj': page, 'events': page.object_list, 'actions': actions,
        'f': {'action': action, 'actor': actor, 'object': obj, 'start': request.GET.get('start', ''),
              'end': request.GET.get('end', '')},
    })


@role_required(ADMIN)
def backups(request):
    page = paginate(request, BackupJob.objects.select_related('triggered_by'))
    return render(request, 'reports/backups.html', {'page_obj': page, 'jobs': page.object_list})


@role_required(ADMIN)
@require_POST
def backup_run(request):
    job = run_backup(triggered_by=request.user)
    services.record_audit(request.user, 'BACKUP_RUN', job, new={'status': job.status}, request=request)
    if job.status == BackupJob.Status.SUCCESS:
        messages.success(request, 'Backup completed.')
    else:
        messages.error(request, f'Backup failed: {job.notes}')
    return redirect('reports:backups')
