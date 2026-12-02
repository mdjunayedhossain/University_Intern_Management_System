"""Smoke test: every page of every role renders with realistic demo data (NF6, NF9)."""

import shutil
import tempfile

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.core.context_processors import MENUS
from apps.core.management.commands.seed_demo import DEMO_PASSWORD
from apps.internships.models import Application, Internship, Placement
from apps.proposals.models import ProjectProposal
from apps.tasks.models import TaskSubmission


TMP_MEDIA = tempfile.mkdtemp()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', MEDIA_ROOT=TMP_MEDIA)
class TestAllPagesRender(TestCase):
    @classmethod
    def setUpTestData(cls):
        with override_settings(MEDIA_ROOT=TMP_MEDIA):
            call_command('seed_demo', '--no-files', verbosity=0)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password=DEMO_PASSWORD))

    def assert_ok(self, url):
        response = self.client.get(url)
        self.assertIn(response.status_code, (200, 302), f'{url} -> {response.status_code}')
        return response

    def test_public_pages(self):
        for name in ('core:home', 'core:public_page', 'accounts:login', 'accounts:register', 'accounts:pending'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for role in ('student', 'university-supervisor', 'company-supervisor'):
            self.assertEqual(self.client.get(reverse('accounts:register_role', args=[role])).status_code, 200)

    def test_menu_pages_for_every_role(self):
        users = {'STUDENT': 'student1', 'UNIVERSITY_SUPERVISOR': 'usv.rahman', 'COMPANY_SUPERVISOR': 'csv.nova',
                 'ADMIN': 'admin'}
        for role, username in users.items():
            self.login(username)
            for _label, url_name, _icon, _group in MENUS[role]:
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200, f'{username} {url_name}')

    def test_detail_pages(self):
        placement = Placement.objects.get(student__user__username='student1')
        submission = TaskSubmission.objects.filter(placement=placement).first()
        proposal = ProjectProposal.objects.filter(student=placement.student).first()
        internship = placement.internship
        application = Application.objects.filter(internship__company__name='Nova Software Ltd.').first()
        pages = {
            'student1': [reverse('internships:internship_detail', args=[internship.pk]), reverse('internships:recommended'),
                         reverse('tasks:submission_detail', args=[submission.pk]), reverse('tasks:submission_create'),
                         reverse('proposals:proposal_detail', args=[proposal.pk]), reverse('meetings:request_create'),
                         reverse('meetings:meeting_list'), reverse('extensions:extension_create'), reverse('core:my_stories'),
                         reverse('core:story_create')],
            'usv.rahman': [reverse('profiles:student_detail', args=[placement.student.pk]),
                           reverse('evaluations:grade_student', args=[placement.pk]), reverse('tasks:task_create'),
                           reverse('tasks:review_queue'), reverse('tasks:placement_summary', args=[placement.pk]),
                           reverse('meetings:schedule'), reverse('proposals:proposal_detail', args=[proposal.pk])],
            'csv.nova': [reverse('internships:post_create'), reverse('internships:post_edit', args=[internship.pk]),
                         reverse('internships:application_detail', args=[application.pk]),
                         reverse('evaluations:company_evaluation', args=[placement.pk]),
                         reverse('tasks:submission_detail', args=[submission.pk])],
            'admin': [reverse('accounts:user_detail', args=[User.objects.get(username='student7').pk]),
                      reverse('accounts:department_list'), reverse('profiles:assignment_edit', args=[placement.student.pk]),
                      reverse('profiles:assignment_edit', args=[placement.student.pk]) + '?suggest=1',
                      reverse('profiles:supervisor_limits'), reverse('core:semester_create'),
                      reverse('core:announcement_create'), reverse('core:story_moderation'), reverse('reports:exports'),
                      reverse('internships:history'), reverse('profiles:student_detail', args=[placement.student.pk]),
                      reverse('meetings:calendar')],
        }
        for username, urls in pages.items():
            self.login(username)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200, f'{username} {url}')
