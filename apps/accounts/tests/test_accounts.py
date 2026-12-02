"""Registration, approval gate (BR1), role permissions (NF6) and admin account actions (ADM-UR2)."""

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts import services
from apps.accounts.models import User
from apps.core.tests import factories as f
from apps.profiles.models import Company, StudentProfile
from apps.reports.models import AuditEvent

LOCMEM = override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')


def reg_data(**extra):
    data = {'first_name': 'Ayesha', 'last_name': 'Akter', 'email': 'ayesha@example.edu', 'username': 'ayesha',
            'phone': '', 'password1': 'Strong-Pass-2027', 'password2': 'Strong-Pass-2027'}
    data.update(extra)
    return data


@LOCMEM
class TestRegistration(TestCase):
    def setUp(self):
        self.dept = f.department()

    def test_student_registration_creates_pending_account(self):
        resp = self.client.post(reverse('accounts:register_role', args=['student']),
                                reg_data(student_id='s-1', department=self.dept.pk))
        self.assertRedirects(resp, reverse('accounts:pending'))
        user = User.objects.get(username='ayesha')
        self.assertEqual(user.approval_status, User.ApprovalStatus.PENDING)
        self.assertEqual(user.student_profile.student_id, 'S-1')

    def test_duplicate_email_and_student_id_rejected(self):
        f.student(student_id='S-1')
        User.objects.create_user('x', 'ayesha@example.edu', 'pw-123456789')
        resp = self.client.post(reverse('accounts:register_role', args=['student']),
                                reg_data(student_id='s-1', department=self.dept.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already exists')
        self.assertContains(resp, 'already registered')

    def test_company_supervisor_registration_creates_pending_company(self):
        self.client.post(reverse('accounts:register_role', args=['company-supervisor']),
                         reg_data(company_name='Acme Ltd', company_industry='Software'))
        user = User.objects.get(username='ayesha')
        self.assertEqual(user.company_supervisor_profile.company.access_status, Company.AccessStatus.PENDING)

    def test_company_supervisor_can_join_approved_company(self):
        comp = f.company()
        self.client.post(reverse('accounts:register_role', args=['company-supervisor']), reg_data(existing_company=comp.pk))
        self.assertEqual(User.objects.get(username='ayesha').company_supervisor_profile.company, comp)


class TestLoginGate(TestCase):
    def test_pending_rejected_suspended_deleted_cannot_log_in(self):
        cases = {User.ApprovalStatus.PENDING: 'waiting for admin approval', User.ApprovalStatus.REJECTED: 'rejected',
                 User.ApprovalStatus.SUSPENDED: 'suspended'}
        for status, text in cases.items():
            u = f.user(approved=False)
            u.approval_status = status
            u.save()
            resp = self.client.post(reverse('accounts:login'), {'username': u.username, 'password': f.PASSWORD})
            self.assertContains(resp, text)
            self.assertNotIn('_auth_user_id', self.client.session)
        u = f.user()
        u.is_active = False
        u.save()
        resp = self.client.post(reverse('accounts:login'), {'username': u.username, 'password': f.PASSWORD})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_approved_user_logs_in_with_email(self):
        u = f.user()
        resp = self.client.post(reverse('accounts:login'), {'username': u.email, 'password': f.PASSWORD})
        self.assertRedirects(resp, reverse('core:dashboard'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('core:dashboard')).status_code, 409)  # no role profile yet

    def test_company_supervisor_blocked_until_company_approved(self):
        csv = f.company_supervisor(comp=f.company(access=Company.AccessStatus.PENDING))
        resp = self.client.post(reverse('accounts:login'), {'username': csv.user.username, 'password': f.PASSWORD})
        self.assertContains(resp, 'company access request')
        csv.company.access_status = Company.AccessStatus.APPROVED
        csv.company.save()
        self.assertTrue(self.client.login(username=csv.user.username, password=f.PASSWORD))

    def test_suspended_after_login_is_logged_out(self):
        u = f.user()
        self.client.login(username=u.username, password=f.PASSWORD)
        User.objects.filter(pk=u.pk).update(approval_status=User.ApprovalStatus.SUSPENDED)
        resp = self.client.get(reverse('core:dashboard'))
        self.assertRedirects(resp, reverse('accounts:login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_logout_requires_post(self):
        u = f.user()
        self.client.login(username=u.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('accounts:logout')).status_code, 405)
        self.client.post(reverse('accounts:logout'))
        self.assertNotIn('_auth_user_id', self.client.session)


class TestRolePermissions(TestCase):
    def test_anonymous_redirected_and_wrong_role_forbidden(self):
        resp = self.client.get(reverse('accounts:user_list'))
        self.assertEqual(resp.status_code, 302)
        stu = f.student()
        self.client.login(username=stu.user.username, password=f.PASSWORD)
        for name in ('accounts:user_list', 'profiles:assignments', 'reports:audit_trail', 'internships:company_posts',
                     'profiles:my_students'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)


@LOCMEM
class TestAdminAccountActions(TestCase):
    def setUp(self):
        self.admin = f.admin_user()

    def test_approve_audits_and_notifies(self):
        u = f.user(approved=False)
        with self.captureOnCommitCallbacks(execute=True):
            services.change_approval(actor=self.admin, user=u, action='approve')
        u.refresh_from_db()
        self.assertTrue(u.is_approved)
        self.assertTrue(AuditEvent.objects.filter(action='ACCOUNT_APPROVED', object_id=str(u.pk)).exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_transition_refused(self):
        u = f.user()
        with self.assertRaises(Exception):
            services.change_approval(actor=self.admin, user=u, action='approve')
        with self.assertRaises(Exception):
            services.change_approval(actor=self.admin, user=self.admin, action='suspend')

    def test_suspend_reactivate_and_soft_delete(self):
        u = f.user()
        services.change_approval(actor=self.admin, user=u, action='suspend')
        services.change_approval(actor=self.admin, user=u, action='reactivate')
        services.delete_account(actor=self.admin, user=u)
        u.refresh_from_db()
        self.assertFalse(u.is_active)
        self.assertTrue(User.objects.filter(pk=u.pk).exists())  # D-009: soft delete keeps history

    def test_non_admin_cannot_manage_accounts(self):
        with self.assertRaises(Exception):
            services.change_approval(actor=f.user(), user=f.user(approved=False), action='approve')

    def test_change_role_only_without_records(self):
        stu = f.student()
        services.change_role(actor=self.admin, user=stu.user, new_role=User.Role.UNIVERSITY_SUPERVISOR,
                             department=stu.department)
        stu.user.refresh_from_db()
        self.assertEqual(stu.user.role, User.Role.UNIVERSITY_SUPERVISOR)
        self.assertFalse(StudentProfile.objects.filter(pk=stu.pk).exists())
        busy = f.student()
        f.application(stu=busy)
        with self.assertRaises(Exception):
            services.change_role(actor=self.admin, user=busy.user, new_role=User.Role.ADMIN)

    def test_admin_views_approve_via_post(self):
        u = f.user(approved=False)
        self.client.login(username=self.admin.username, password=f.PASSWORD)
        resp = self.client.post(reverse('accounts:user_action', args=[u.pk, 'approve']))
        self.assertEqual(resp.status_code, 302)
        u.refresh_from_db()
        self.assertTrue(u.is_approved)
