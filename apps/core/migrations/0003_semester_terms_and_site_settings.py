"""Semesters get a term (Spring/Summer/Fall) and year; system settings become editable by the admin."""

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

TERMS = {'spring': 'SPRING', 'summer': 'SUMMER', 'fall': 'FALL', 'autumn': 'FALL'}


def fill_term_and_year(apps, schema_editor):
    """Read term and year from existing names such as 'Spring 2027'; otherwise derive them from the start date."""
    Semester = apps.get_model('core', 'Semester')
    used = set()
    for sem in Semester.objects.order_by('start_date'):
        words = sem.name.lower().split()
        term = next((TERMS[w] for w in words if w in TERMS), None)
        year = next((int(w) for w in words if w.isdigit() and len(w) == 4), None)
        if term is None:
            month = sem.start_date.month
            term = 'SPRING' if month <= 4 else 'SUMMER' if month <= 8 else 'FALL'
        year = year or sem.start_date.year
        while (term, year) in used:  # keep the new unique constraint valid
            year += 1
        used.add((term, year))
        sem.term, sem.year = term, year
        sem.name = f"{term.title()} {year}"
        sem.save(update_fields=['term', 'year', 'name'])


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_publicinternstory_is_hidden_by_admin_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='semester',
            name='term',
            field=models.CharField(choices=[('SPRING', 'Spring'), ('SUMMER', 'Summer'), ('FALL', 'Fall')],
                                   default='SPRING', max_length=10),
        ),
        migrations.AddField(
            model_name='semester',
            name='year',
            field=models.PositiveSmallIntegerField(default=2026, validators=[
                django.core.validators.MinValueValidator(2000), django.core.validators.MaxValueValidator(2100)]),
            preserve_default=False,
        ),
        migrations.RunPython(fill_term_and_year, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='semester',
            name='name',
            field=models.CharField(editable=False, help_text='Built from term and year.', max_length=60, unique=True),
        ),
        migrations.AddConstraint(
            model_name='semester',
            constraint=models.UniqueConstraint(fields=('term', 'year'), name='unique_semester_term_year'),
        ),
        migrations.CreateModel(
            name='SiteSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('university_name', models.CharField(default='East Valley University', max_length=150)),
                ('system_name', models.CharField(default='UIMS', help_text='Short name shown in the menu and emails.', max_length=40)),
                ('support_email', models.EmailField(blank=True, help_text='Shown to users who need help.', max_length=254)),
                ('student_registration_open', models.BooleanField(default=True)),
                ('supervisor_registration_open', models.BooleanField(default=True, help_text='University supervisors.')),
                ('company_registration_open', models.BooleanField(default=True, help_text='Company supervisors and companies.')),
                ('default_max_students', models.PositiveSmallIntegerField(default=10, help_text='Limit given to newly registered university supervisors (BR8).', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(200)])),
                ('max_upload_mb', models.PositiveSmallIntegerField(default=10, help_text='Largest file users can upload.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(50)])),
                ('default_meeting_minutes', models.PositiveSmallIntegerField(default=30, validators=[django.core.validators.MinValueValidator(10), django.core.validators.MaxValueValidator(240)])),
                ('email_notifications', models.BooleanField(default=True, help_text='Send notification emails (dashboard alerts are always on).')),
                ('ai_text_enabled', models.BooleanField(default=True, help_text='AI drafting and summaries. Matching always works.')),
                ('ai_model', models.CharField(blank=True, help_text='Empty = choose the best available model automatically.', max_length=100)),
                ('ai_user_hourly_limit', models.PositiveSmallIntegerField(default=20, help_text='AI requests per user per hour (0 = no limit).', validators=[django.core.validators.MaxValueValidator(1000)])),
                ('ai_timeout_seconds', models.PositiveSmallIntegerField(default=15, validators=[django.core.validators.MinValueValidator(3), django.core.validators.MaxValueValidator(60)])),
                ('public_page_enabled', models.BooleanField(default=True, help_text='Show the public intern page to visitors.')),
                ('backup_keep', models.PositiveSmallIntegerField(default=30, help_text='Number of backups to keep.', validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(365)])),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={'verbose_name': 'site settings', 'verbose_name_plural': 'site settings'},
        ),
    ]
