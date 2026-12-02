"""Semester terms (Spring/Summer/Fall) and admin-editable system settings (ADM-SR1.2, FB-005)."""

from datetime import date

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core import ai
from apps.core.models import Semester, SiteSettings
from apps.core.tests import factories as f
from apps.core.validators import validate_file_size
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.reports.models import AuditEvent


class TestSemesterTerms(TestCase):
    def test_term_for_dates_and_neighbours(self):
        self.assertEqual(Semester.term_for(date(2026, 1, 15)), ('SPRING', 2026))
        self.assertEqual(Semester.term_for(date(2026, 6, 1)), ('SUMMER', 2026))
        self.assertEqual(Semester.term_for(date(2026, 12, 1)), ('FALL', 2026))
        self.assertEqual(Semester.next_term('FALL', 2026), ('SPRING', 2027))
        self.assertEqual(Semester.previous_term('SPRING', 2027), ('FALL', 2026))
        self.assertEqual(Semester.standard_dates('SUMMER', 2026), (date(2026, 5, 1), date(2026, 8, 31)))

    def test_name_built_from_term_and_unique(self):
        sem = Semester.objects.create(term='SUMMER', year=2026, start_date=date(2026, 5, 1), end_date=date(2026, 8, 31))
        self.assertEqual(sem.name, 'Summer 2026')
        dup = Semester(term='SUMMER', year=2026, start_date=date(2026, 5, 2), end_date=date(2026, 8, 30))
        with self.assertRaises(ValidationError):
            dup.full_clean()

    def test_admin_creates_and_switches_current_semester(self):
        admin = f.admin_user()
        self.client.login(username=admin.username, password=f.PASSWORD)
        resp = self.client.get(reverse('core:semester_create'))
        self.assertContains(resp, 'name="term"')
        self.client.post(reverse('core:semester_create'), {'term': 'FALL', 'year': 2030, 'start_date': '2030-09-01',
                                                            'end_date': '2030-12-31', 'late_rule': 'MARK_LATE',
                                                            'is_current': 'on'})
        fall = Semester.objects.get(name='Fall 2030')
        spring = Semester.objects.create(term='SPRING', year=2031, start_date=date(2031, 1, 1), end_date=date(2031, 4, 30))
        self.client.post(reverse('core:semester_make_current', args=[spring.pk]))
        fall.refresh_from_db()
        spring.refresh_from_db()
        self.assertTrue(spring.is_current)
        self.assertFalse(fall.is_current)


class TestSiteSettings(TestCase):
    def setUp(self):
        self.admin = f.admin_user()
        self.site = SiteSettings.load()

    def test_settings_page_admin_only_and_audited(self):
        self.client.login(username=f.student().user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:site_settings')).status_code, 403)
        self.client.login(username=self.admin.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:site_settings')).status_code, 200)
        data = {'university_name': 'North Campus University', 'system_name': 'NCU-IMS', 'support_email': '',
                'student_registration_open': 'on', 'company_registration_open': 'on', 'default_max_students': 8,
                'max_upload_mb': 5, 'default_meeting_minutes': 45, 'email_notifications': 'on', 'ai_model': '',
                'ai_user_hourly_limit': 10, 'ai_timeout_seconds': 15, 'public_page_enabled': 'on', 'backup_keep': 14}
        resp = self.client.post(reverse('core:site_settings'), data)
        self.assertRedirects(resp, reverse('core:site_settings'))
        site = SiteSettings.load()
        self.assertEqual((site.system_name, site.default_max_students, site.supervisor_registration_open),
                         ('NCU-IMS', 8, False))
        event = AuditEvent.objects.get(action='SETTINGS_CHANGED')
        self.assertEqual(event.new_value['system_name'], 'NCU-IMS')
        self.assertContains(self.client.get(reverse('core:dashboard')), 'NCU-IMS')

    def test_closed_registration_is_refused(self):
        self.site.student_registration_open = False
        self.site.save()
        resp = self.client.get(reverse('accounts:register_role', args=['student']))
        self.assertRedirects(resp, reverse('accounts:register'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('accounts:register')), 'Registration closed')

    def test_public_page_can_be_hidden(self):
        self.site.public_page_enabled = False
        self.site.save()
        self.assertEqual(self.client.get(reverse('core:public_page')).status_code, 404)
        self.site.public_page_enabled = True
        self.site.save()
        self.assertEqual(self.client.get(reverse('core:public_page')).status_code, 200)

    def test_upload_limit_follows_setting(self):
        self.site.max_upload_mb = 1
        self.site.save()
        with self.assertRaises(ValidationError):
            validate_file_size(SimpleUploadedFile('big.pdf', b'x' * (1024 * 1024 + 1)))
        validate_file_size(SimpleUploadedFile('ok.pdf', b'x' * 1024))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_email_switch(self):
        self.site.email_notifications = False
        self.site.save()
        user = f.user(email='real@example.com')
        with self.captureOnCommitCallbacks(execute=True):
            n = notify(user, Notification.EventType.SYSTEM, 'T', 'M')
        self.assertFalse(n.send_email)
        self.assertEqual(len(mail.outbox), 0)

    def test_ai_switch_and_new_supervisor_limit(self):
        self.site.ai_text_enabled = False
        self.site.default_max_students = 3
        self.site.save()
        self.assertFalse(ai.text_features_enabled())
        from apps.profiles.services import register_university_supervisor
        dept = f.department()
        user = register_university_supervisor(data={'username': 'newsup', 'email': 'newsup@example.com', 'first_name': 'N',
                                                    'last_name': 'S', 'phone': '', 'password': 'Strong-Pass-2027'},
                                              department=dept)
        self.assertEqual(user.university_supervisor_profile.max_students, 3)
