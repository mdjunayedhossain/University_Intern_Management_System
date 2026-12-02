"""System settings page for the University Admin (ADM-SR1.2)."""

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.forms.models import model_to_dict
from django.shortcuts import redirect, render

from apps.accounts.permissions import ADMIN, role_required
from apps.reports.services import record_audit

from .ai import providers
from .forms import StyledFormMixin
from .models import Semester, SiteSettings

SECTIONS = [
    ('Institution', 'Names shown in the menu, page titles, emails and on certificates.',
     ['university_name', 'system_name', 'support_email']),
    ('Registration', 'Who can create an account. Every new account still needs admin approval (BR1).',
     ['student_registration_open', 'supervisor_registration_open', 'company_registration_open']),
    ('Internships', 'Defaults used across the internship workflow.',
     ['default_max_students', 'max_upload_mb', 'default_meeting_minutes']),
    ('Notifications', 'Dashboard alerts are always created; email delivery can be switched off.',
     ['email_notifications']),
    ('AI assistant', 'Drafting and summaries. Matching and allocation suggestions run locally and are always available.',
     ['ai_text_enabled', 'ai_model', 'ai_user_hourly_limit', 'ai_timeout_seconds']),
    ('Public page and data', 'Visibility of the public intern page and how many backups are kept.',
     ['public_page_enabled', 'backup_keep']),
]


class SiteSettingsForm(StyledFormMixin, forms.ModelForm):
    ai_model = forms.ChoiceField(required=False, label='AI model')

    class Meta:
        model = SiteSettings
        fields = [name for _title, _text, names in SECTIONS for name in names]
        labels = {
            'student_registration_open': 'Students can register',
            'supervisor_registration_open': 'University supervisors can register',
            'company_registration_open': 'Companies can register',
            'default_max_students': 'Default student limit per supervisor',
            'max_upload_mb': 'Maximum upload size (MB)',
            'default_meeting_minutes': 'Default meeting length (minutes)',
            'email_notifications': 'Send notification emails',
            'ai_text_enabled': 'AI drafting and summaries',
            'ai_user_hourly_limit': 'AI requests per user per hour',
            'ai_timeout_seconds': 'AI timeout (seconds)',
            'public_page_enabled': 'Public intern page is visible',
            'backup_keep': 'Backups to keep',
        }

    col_classes = {'university_name': 'col-md-6', 'system_name': 'col-md-3', 'support_email': 'col-md-3',
                   'default_max_students': 'col-md-4', 'max_upload_mb': 'col-md-4', 'default_meeting_minutes': 'col-md-4',
                   'ai_model': 'col-md-6', 'ai_user_hourly_limit': 'col-md-3', 'ai_timeout_seconds': 'col-md-3',
                   'backup_keep': 'col-md-4'}

    def __init__(self, *args, models=(), **kwargs):
        super().__init__(*args, **kwargs)
        choices = [('', 'Automatic (best available model)')] + [(m, m) for m in models]
        current = self.instance.ai_model
        if current and current not in models:
            choices.append((current, f'{current} (not available for this key)'))
        self.fields['ai_model'].choices = choices
        self.fields['ai_model'].help_text = ('Models your AI key can use right now.' if models
                                             else 'No model list available (no AI key, or the provider is unreachable).')



def database_label():
    db = settings.DATABASES['default']
    engine = db['ENGINE'].rsplit('.', 1)[-1]
    if engine == 'sqlite3':
        return 'SQLite (development file)'
    if 'postgresql' in engine:
        return f"PostgreSQL ({db.get('NAME')} on {db.get('HOST') or 'localhost'})"
    return engine


def email_label():
    backend = settings.EMAIL_BACKEND.rsplit('.', 1)[0].rsplit('.', 1)[-1]
    labels = {'console': 'Console (printed in the server log)', 'locmem': 'In-memory (tests)',
              'filebased': 'Saved to files', 'dummy': 'Disabled'}
    if backend == 'smtp':
        host = settings.EMAIL_HOST
        name = 'Gmail SMTP' if 'gmail' in host else 'SMTP'
        sender = settings.EMAIL_HOST_USER or settings.DEFAULT_FROM_EMAIL
        return f'{name} ({host}:{settings.EMAIL_PORT})' + (f', sending as {sender}' if sender else '')
    return labels.get(backend, backend)

def ai_status():
    remote = providers.remote_enabled()
    return {
        'provider': settings.AI_PROVIDER, 'remote': remote,
        'key_configured': bool(settings.AI_API_KEY),
        'model_in_use': providers.model_name() if remote else 'Built-in assistant (local)',
        'cooling_down': providers.cooling_down(),
    }


@role_required(ADMIN)
def site_settings_view(request):
    obj = SiteSettings.load()
    models = providers.available_models() if providers.remote_enabled() else []
    form = SiteSettingsForm(request.POST or None, instance=obj, models=models)
    if request.method == 'POST' and form.is_valid():
        old = model_to_dict(SiteSettings.load(), fields=form.Meta.fields)
        with transaction.atomic():
            saved = form.save(commit=False)
            saved.updated_by = request.user
            saved.save()
            new = model_to_dict(saved, fields=form.Meta.fields)
            changed = {k: v for k, v in new.items() if old.get(k) != v}
            if changed:
                record_audit(request.user, 'SETTINGS_CHANGED', saved, old={k: old[k] for k in changed}, new=changed,
                             request=request)
        messages.success(request, 'Settings saved.' if changed else 'No changes to save.')
        return redirect('core:site_settings')
    sections = [{'title': t, 'text': x, 'fields': [form[n] for n in names]} for t, x, names in SECTIONS]
    return render(request, 'core/site_settings.html', {
        'form': form, 'sections': sections, 'ai': ai_status(), 'settings_obj': obj,
        'semester_count': Semester.objects.count(), 'current_semester_obj': Semester.objects.filter(is_current=True).first(),
        'email_backend': email_label(), 'db_engine': database_label(),
    })
