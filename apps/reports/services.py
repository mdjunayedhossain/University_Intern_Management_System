"""Audit trail service (ADM-UR7, NF7, ADM-FR12). Append-only."""

import json

from django.core.serializers.json import DjangoJSONEncoder

from .models import AuditEvent


def _jsonable(value):
    if value is None:
        return None
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')
    return ip or None


def record_audit(actor, action, obj=None, old=None, new=None, request=None, object_type='', object_id=''):
    """
    Write one audit event. Call it inside the same transaction as the change it records.

    ``obj`` may be a model instance; otherwise pass ``object_type``/``object_id``.
    """
    if obj is not None:
        object_type = object_type or obj._meta.label
        object_id = object_id or str(obj.pk)
    return AuditEvent.objects.create(
        actor=actor if actor is not None and actor.is_authenticated else None,
        action=action,
        object_type=object_type or 'system',
        object_id=str(object_id or ''),
        old_value=_jsonable(old),
        new_value=_jsonable(new),
        ip_address=client_ip(request),
    )


# --- Report exports (ADM-SR6.3, ADM-FR10) ------------------------------------------------------------------------

def generate_report(*, actor, report_type, file_format, semester=None, department=None, request=None):
    """Build the report rows, write a PDF or Excel file, store it as a Report and audit it."""
    from django.core.files.base import ContentFile
    from django.utils import timezone

    from apps.core.exporters import SimplePDF, build_xlsx

    from .models import Report
    from .selectors import report_rows

    headers, rows = report_rows(report_type, semester=semester, department=department)
    label = Report.ReportType(report_type).label
    scope = ', '.join(filter(None, [f'Semester {semester}' if semester else '', f'Department {department.code}' if department else '']))
    title = f'{label}' + (f' ({scope})' if scope else '')
    stamp = timezone.localtime()
    if file_format == Report.FileFormat.EXCEL:
        content = build_xlsx(headers, rows, sheet_name=label, title=f'UIMS - {title} - {stamp:%d %b %Y %H:%M}')
        ext = 'xlsx'
    else:
        landscape = len(headers) > 6
        pdf = SimplePDF(title=f'UIMS {title}', landscape=landscape)
        pdf.rect(0, pdf.height - 70, pdf.width, 70, fill='#10233A')
        pdf.text(40, pdf.height - 42, 'University Intern Management System', size=11, color='#F2A93B', bold=True)
        pdf.text(40, pdf.height - 60, title, size=16, color='#FFFFFF', bold=True)
        pdf.text(pdf.width - 40, pdf.height - 60, f'{stamp:%d %b %Y %H:%M} · {len(rows)} rows', size=9,
                 color='#E2E7EE', align='right')
        usable = pdf.width - 80
        widths = [usable / len(headers)] * len(headers)
        y = pdf.table(40, pdf.height - 100, headers, rows, widths, size=8 if landscape else 9)
        if not rows:
            pdf.text(40, y - 20, 'No records match the selected filters.', size=10, color='#5A6575')
        content = pdf.render()
        ext = 'pdf'
    report = Report.objects.create(
        generated_by=actor, report_type=report_type, file_format=file_format,
        parameters={'semester': getattr(semester, 'pk', None), 'department': getattr(department, 'pk', None),
                     'rows': len(rows)},
    )
    report.file.save(f'{report_type.lower()}-{stamp:%Y%m%d-%H%M%S}.{ext}', ContentFile(content), save=True)
    record_audit(actor, 'REPORT_GENERATED', report, new={'type': report_type, 'format': file_format, 'rows': len(rows)},
                 request=request)
    return report
