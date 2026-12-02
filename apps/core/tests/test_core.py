"""Protected files (NF3), AI rules (NF1, NF2, NF5), semesters, public page privacy (NF11), exporters."""

import shutil
import tempfile
import zipfile
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core import ai, services
from apps.core.ai import providers
from apps.core.exporters import SimplePDF, build_xlsx
from apps.core.models import PublicInternStory, Semester
from apps.core.tests import factories as f

TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class TestProtectedFiles(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.parts = f.full_placement()
        self.student = self.parts['student']
        self.student.cv_file = SimpleUploadedFile('cv.pdf', b'%PDF-1.4 cv', content_type='application/pdf')
        self.student.save()
        self.url = reverse('core:file_download', args=['cv', self.student.pk])

    def get_as(self, user):
        self.client.logout()
        if user:
            self.client.login(username=user.username, password=f.PASSWORD)
        return self.client.get(self.url)

    def test_owner_supervisors_and_admin_can_download(self):
        for user in (self.student.user, self.parts['usv'].user, self.parts['csv'].user, f.admin_user()):
            self.assertEqual(self.get_as(user).status_code, 200, user)

    def test_other_users_get_404_and_anonymous_redirect(self):
        self.assertEqual(self.get_as(f.student().user).status_code, 404)
        self.assertEqual(self.get_as(f.university_supervisor().user).status_code, 404)
        self.assertEqual(self.get_as(f.company_supervisor().user).status_code, 404)
        self.assertEqual(self.get_as(None).status_code, 302)

    def test_unknown_kind_and_missing_file(self):
        self.client.login(username=self.student.user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['secret', 1])).status_code, 404)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['proposal', 999])).status_code, 404)

    def test_media_url_is_not_served(self):
        self.assertEqual(self.client.get('/media/' + self.student.cv_file.name).status_code, 404)


class TestAI(TestCase):
    def test_match_score_ignores_personal_fields(self):
        intern = f.internship(requirements='python, django, sql')
        a = f.student(skills='python, django, sql')
        b = f.student(skills='python, django, sql')
        b.user.first_name, b.user.last_name, b.user.email, b.user.phone = 'Zed', 'Other', 'z@x.edu', '01999'
        b.user.save()
        b.cgpa = Decimal('1.00')
        b.department = a.department
        b.save()
        self.assertEqual(ai.match_score(a, intern), ai.match_score(b, intern))
        self.assertGreater(ai.match_score(a, intern), ai.match_score(f.student(skills='painting'), intern))

    def test_allocation_prefers_same_department_and_skips_full(self):
        dept = f.department()
        stu = f.student(dept=dept)
        same = f.university_supervisor(dept=dept)
        f.university_supervisor()
        full = f.university_supervisor(dept=dept, max_students=1)
        f.assign(f.student(), full)
        ranked = ai.suggest_allocation(stu)
        self.assertEqual(ranked[0]['supervisor'], same)
        self.assertNotIn(full, [r['supervisor'] for r in ranked])

    @override_settings(AI_PROVIDER='local')
    def test_local_drafting(self):
        draft = ai.draft_internship_post(title='Data Analyst Intern', field='Data', skills='python, sql')
        self.assertIn('python', draft['requirements'])

    @override_settings(AI_PROVIDER='none')
    def test_text_features_can_be_disabled(self):
        with self.assertRaises(ai.AIUnavailable):
            ai.draft_internship_post(title='X')

    @override_settings(AI_PROVIDER='groq', AI_API_KEY='test-key')
    def test_remote_provider_used_and_falls_back_on_failure(self):
        with mock.patch.object(providers, 'chat', return_value='A short helpful comment.') as chat:
            self.assertEqual(ai.draft_review_comment(submission_text='Built the API', rating='GOOD')['comments'],
                             'A short helpful comment.')
            self.assertTrue(chat.called)
        with mock.patch.object(providers, 'chat', side_effect=providers.ProviderError('down')):
            self.assertTrue(ai.draft_review_comment(submission_text='Built the API', rating='GOOD')['comments'])

    @override_settings(AI_PROVIDER='groq', AI_API_KEY='test-key', AI_TIMEOUT_SECONDS=1)
    def test_groq_request_shape_and_timeout_handling(self):
        with mock.patch('urllib.request.urlopen', side_effect=TimeoutError) as urlopen:
            with self.assertRaises(providers.ProviderError):
                providers.chat('hello')
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, 'https://api.groq.com/openai/v1/chat/completions')
        self.assertEqual(urlopen.call_args[1]['timeout'], 1)


class TestProviderResilience(TestCase):
    def setUp(self):
        providers._cache.update(models=None, fetched_at=0.0, resolved=None, cooldown_until=0.0)

    tearDown = setUp

    @override_settings(AI_PROVIDER='groq', AI_API_KEY='k', AI_MODEL='retired-model')
    def test_retired_model_falls_back_to_available(self):
        with mock.patch.object(providers, '_request', return_value={'data': [
                {'id': 'whisper-large-v3'}, {'id': 'openai/gpt-oss-20b'}, {'id': 'openai/gpt-oss-120b'}]}):
            self.assertEqual(providers.model_name(), 'openai/gpt-oss-120b')

    @override_settings(AI_PROVIDER='groq', AI_API_KEY='k', AI_MODEL='openai/gpt-oss-20b')
    def test_configured_model_kept_when_available(self):
        with mock.patch.object(providers, '_request', return_value={'data': [{'id': 'openai/gpt-oss-20b'}]}):
            self.assertEqual(providers.model_name(), 'openai/gpt-oss-20b')

    @override_settings(AI_PROVIDER='groq', AI_API_KEY='k', AI_MODEL='openai/gpt-oss-120b')
    def test_rate_limit_starts_cooldown_and_local_fallback(self):
        import io
        import urllib.error
        from email.message import Message
        headers = Message()
        headers['retry-after'] = '30'
        err = urllib.error.HTTPError('u', 429, 'Too Many Requests', headers, io.BytesIO(b'{}'))
        providers._cache.update(models=['openai/gpt-oss-120b'], fetched_at=9e18, resolved='openai/gpt-oss-120b')
        with mock.patch.object(providers, '_request', side_effect=err) as req:
            self.assertTrue(ai.draft_review_comment(submission_text='Built it', rating='GOOD')['comments'])
            self.assertTrue(providers.cooling_down())
            ai.draft_review_comment(submission_text='Built it', rating='GOOD')
            self.assertEqual(req.call_count, 1)  # no second remote call during cooldown

    def test_reply_cleaning_and_wait_parsing(self):
        self.assertEqual(providers.clean_reply('<think>x</think> **Good**‑work  \nnext  '), 'Good-work\nnext')
        self.assertAlmostEqual(providers._parse_wait('7m12s'), 432)
        self.assertAlmostEqual(providers._parse_wait('697ms'), 0.697)

    def test_per_user_hourly_quota(self):
        from django.core.cache import cache

        from apps.core.models import SiteSettings
        cache.clear()
        site = SiteSettings.load()
        site.ai_user_hourly_limit = 2
        site.save()
        csv = f.company_supervisor()
        self.client.login(username=csv.user.username, password=f.PASSWORD)
        url = reverse('internships:api_draft_post')
        codes = [self.client.post(url, '{"title": "Intern"}', content_type='application/json').status_code
                 for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])


class TestSemestersAndPublicPage(TestCase):
    def test_only_one_current_semester(self):
        admin = f.admin_user()
        first = f.semester(current=True)
        second = Semester(term=Semester.Term.FALL, year=2099, start_date=first.start_date, end_date=first.end_date, is_current=True)
        services.save_semester(actor=admin, semester=second)
        first.refresh_from_db()
        self.assertFalse(first.is_current)

    def test_public_page_hides_private_fields_without_opt_in(self):
        parts = f.full_placement()
        stu = parts['student']
        stu.cgpa = Decimal('3.91')
        stu.save()
        stu.user.phone = '01711-123456'
        stu.user.save()
        PublicInternStory.objects.create(student=stu, company=parts['internship'].company, title='Great summer',
                                         experience_text='Learned a lot.', is_visible=True)
        resp = self.client.get(reverse('core:public_page'))
        self.assertContains(resp, 'Great summer')
        for private in (stu.user.email, '01711-123456', '3.91'):
            self.assertNotContains(resp, private)
        stu.public_profile_opt_in = True
        stu.save()
        resp = self.client.get(reverse('core:public_page'))
        self.assertContains(resp, stu.user.email)
        self.assertContains(resp, '3.91')

    def test_hidden_and_invisible_stories_never_shown(self):
        parts = f.full_placement()
        PublicInternStory.objects.create(student=parts['student'], company=parts['internship'].company,
                                         title='Private draft', experience_text='x', is_visible=False)
        PublicInternStory.objects.create(student=parts['student'], company=parts['internship'].company,
                                         title='Hidden one', experience_text='x', is_visible=True, is_hidden_by_admin=True)
        resp = self.client.get(reverse('core:public_page'))
        self.assertNotContains(resp, 'Private draft')
        self.assertNotContains(resp, 'Hidden one')


class TestExporters(TestCase):
    def test_xlsx_and_pdf_are_well_formed(self):
        data = build_xlsx(['Name', 'Score'], [['Ayesha', 91.5], ['Rafi & <Co>', 70]], title='Test')
        import io
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIn('xl/worksheets/sheet1.xml', z.namelist())
            self.assertIn('Rafi &amp; &lt;Co&gt;', z.read('xl/worksheets/sheet1.xml').decode())
        pdf = SimplePDF('T')
        pdf.table(40, 800, ['A', 'B'], [[str(i), 'row (with) parens'] for i in range(120)], [100, 300])
        out = pdf.render()
        self.assertTrue(out.startswith(b'%PDF-1.4'))
        self.assertGreater(len(pdf.pages), 1)
