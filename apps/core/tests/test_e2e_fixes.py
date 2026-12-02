"""Regression tests for issues found in the end-to-end browser check (FB-007)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.forms import DepartmentForm
from apps.accounts.models import User
from apps.core import ai
from apps.core.tests import factories as f
from apps.evaluations import services as evaluation_services
from apps.internships.models import Placement
from apps.profiles import services as profile_services
from apps.profiles.access import can_view_student, students_visible_to
from apps.profiles.models import Company, StudentProfile
from apps.reports.models import AuditEvent, action_label
from apps.tasks.models import TaskReview
from apps.tasks.views import ReviewForm


class TestCompletedStudentStaysVisible(TestCase):
    """Completing an internship ends the assignment, but the supervisor keeps read access to the history."""

    def setUp(self):
        self.parts = f.full_placement()
        self.usv = self.parts['usv'].user
        self.student = self.parts['student']

    def complete(self):
        self.parts['placement'].status = Placement.Status.COMPLETED
        self.parts['placement'].save(update_fields=['status'])
        self.student.status = StudentProfile.Status.COMPLETED
        self.student.save(update_fields=['status'])
        self.student.supervisor_assignments.update(is_active=False)

    def test_former_supervisor_can_read_completed_student(self):
        self.complete()
        self.assertTrue(can_view_student(self.usv, self.student))
        self.assertIn(self.student, students_visible_to(self.usv))

    def test_ended_assignment_without_completion_gives_no_access(self):
        self.student.supervisor_assignments.update(is_active=False)
        self.assertFalse(can_view_student(self.usv, self.student))

    def test_other_supervisor_cannot_read(self):
        self.complete()
        other = f.university_supervisor().user
        self.assertFalse(can_view_student(other, self.student))


class TestCompanyApprovalApprovesRequester(TestCase):
    def test_pending_requester_is_approved_with_the_company(self):
        admin = f.admin_user()
        comp = f.company(access=Company.AccessStatus.PENDING)
        csv = f.company_supervisor(approved=False, comp=comp)
        comp = profile_services.review_company_access(actor=admin, company=comp, approve=True)
        csv.user.refresh_from_db()
        self.assertEqual(csv.user.approval_status, User.ApprovalStatus.APPROVED)
        self.assertEqual(comp.accounts_approved, 1)
        self.assertTrue(AuditEvent.objects.filter(action='ACCOUNT_APPROVED', object_id=str(csv.user.pk)).exists())
        self.assertTrue(self.client.login(username=csv.user.username, password=f.PASSWORD))

    def test_rejecting_company_leaves_account_pending(self):
        admin = f.admin_user()
        comp = f.company(access=Company.AccessStatus.PENDING)
        csv = f.company_supervisor(approved=False, comp=comp)
        profile_services.review_company_access(actor=admin, company=comp, approve=False)
        csv.user.refresh_from_db()
        self.assertEqual(csv.user.approval_status, User.ApprovalStatus.PENDING)


class TestDepartmentForm(TestCase):
    def test_code_is_upper_cased(self):
        form = DepartmentForm({'name': 'Civil  Engineering', 'code': ' ce ', 'is_active': True})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['code'], 'CE')
        self.assertEqual(form.cleaned_data['name'], 'Civil Engineering')

    def test_duplicates_are_case_insensitive(self):
        f.department(name='Computer Science', code='CSE')
        form = DepartmentForm({'name': 'computer science', 'code': 'cse', 'is_active': True})
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)
        self.assertIn('code', form.errors)

    def test_editing_keeps_own_code(self):
        dept = f.department(name='Pharmacy', code='PHR')
        form = DepartmentForm({'name': 'Pharmacy', 'code': 'phr', 'is_active': False}, instance=dept)
        self.assertTrue(form.is_valid(), form.errors)


class TestReadableLabels(TestCase):
    def test_audit_action_label(self):
        self.assertEqual(action_label('ACCOUNT_APPROVED'), 'Account approved')
        self.assertEqual(action_label(''), '')

    def test_weights_error_shows_plain_number(self):
        sem = f.semester()
        admin = f.admin_user()
        with self.assertRaises(ValidationError) as ctx:
            evaluation_services.set_grading_weights(actor=admin, semester=sem, weights={
                'UNIVERSITY_SUPERVISOR': Decimal('50'), 'COMPANY_SUPERVISOR': Decimal('40'),
                'FINAL_REPORT': Decimal('20')})
        self.assertIn('110%', ' '.join(ctx.exception.messages))
        self.assertNotIn('E+', ' '.join(ctx.exception.messages))

    def test_match_terms_drop_words_inside_phrases(self):
        self.assertEqual(ai.readable_terms({'power', 'bi', 'power bi', 'sql'}), ['power bi', 'sql'])


class TestReviewFormByReviewer(TestCase):
    def test_university_supervisor_must_rate(self):
        form = ReviewForm({'rating': '', 'comments': 'ok'}, kind=TaskReview.ReviewerKind.UNIVERSITY)
        self.assertFalse(form.is_valid())
        self.assertIn('rating', form.errors)
        self.assertNotIn(('', 'No rating'), form.fields['rating'].choices)

    def test_company_supervisor_must_comment(self):
        form = ReviewForm({'rating': 'GOOD', 'comments': ''}, kind=TaskReview.ReviewerKind.COMPANY)
        self.assertFalse(form.is_valid())
        self.assertIn('comments', form.errors)


class TestFavicon(TestCase):
    def test_favicon_redirects_to_svg(self):
        response = self.client.get('/favicon.ico')
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response['Location'].endswith('img/favicon.svg'))


class TestLocalTimes(TestCase):
    def test_backup_file_name_property(self):
        from apps.reports.models import BackupJob
        job = BackupJob(storage_path='E:\\data\\backups\\uims-backup-1.sqlite3')
        self.assertEqual(job.file_name, 'uims-backup-1.sqlite3')
