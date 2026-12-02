"""Profiles, CV validation, company access, assignments and the BR8 limit."""

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.core.tests import factories as f
from apps.profiles import services
from apps.profiles.models import Company, SupervisorAssignment
from apps.reports.models import AuditEvent


class TestProfileEditing(TestCase):
    def setUp(self):
        self.student = f.student()
        self.client.login(username=self.student.user.username, password=f.PASSWORD)

    def post(self, **extra):
        data = {'user-first_name': 'Ayesha', 'user-last_name': 'Akter', 'user-phone': '',
                'user-email': self.student.user.email,
                'profile-department': self.student.department.pk, 'profile-batch': '2021', 'profile-cgpa': '3.50',
                'profile-skills': 'python', 'profile-projects': ''}
        data.update(extra)
        return self.client.post(reverse('profiles:my_profile'), data)

    def test_student_edits_own_profile(self):
        self.assertRedirects(self.post(), reverse('profiles:my_profile'))
        self.student.refresh_from_db()
        self.assertEqual(str(self.student.cgpa), '3.50')

    def test_cv_type_and_size_validated(self):
        resp = self.post(**{'profile-cv_file': SimpleUploadedFile('cv.exe', b'MZ')})
        self.assertContains(resp, 'File extension')
        from apps.core.models import SiteSettings
        site = SiteSettings.load()
        site.max_upload_mb = 1
        site.save()
        resp = self.post(**{'profile-cv_file': SimpleUploadedFile('cv.pdf', b'%PDF' + b'x' * (1024 * 1024))})
        self.assertContains(resp, 'too large')

    def test_student_id_not_editable(self):
        self.post(**{'profile-student_id': 'HACKED'})
        self.student.refresh_from_db()
        self.assertNotEqual(self.student.student_id, 'HACKED')

    def test_supervisor_sees_only_assigned_students(self):
        usv = f.university_supervisor()
        f.assign(self.student, usv)
        other = f.student()
        self.client.login(username=usv.user.username, password=f.PASSWORD)
        resp = self.client.get(reverse('profiles:my_students'))
        self.assertContains(resp, self.student.student_id)
        self.assertNotContains(resp, other.student_id)
        self.assertEqual(self.client.get(reverse('profiles:student_detail', args=[other.pk])).status_code, 404)


class TestCompanyAccess(TestCase):
    def test_review_approves_and_audits(self):
        admin = f.admin_user()
        comp = f.company(access=Company.AccessStatus.PENDING)
        f.company_supervisor(comp=comp)
        services.review_company_access(actor=admin, company=comp, approve=True, remark='Welcome')
        comp.refresh_from_db()
        self.assertEqual(comp.access_status, Company.AccessStatus.APPROVED)
        self.assertTrue(AuditEvent.objects.filter(action='COMPANY_ACCESS_APPROVED').exists())
        with self.assertRaises(ValidationError):
            services.review_company_access(actor=admin, company=comp, approve=False)


class TestAssignments(TestCase):
    def setUp(self):
        self.admin = f.admin_user()

    def test_limit_cannot_be_exceeded(self):  # BR8
        usv = f.university_supervisor(max_students=1)
        services.assign_supervisors(actor=self.admin, student=f.student(), university_supervisor=usv)
        with self.assertRaises(ValidationError):
            services.assign_supervisors(actor=self.admin, student=f.student(), university_supervisor=usv)
        self.assertEqual(SupervisorAssignment.objects.filter(university_supervisor=usv, is_active=True).count(), 1)

    def test_reassignment_keeps_one_active_assignment(self):
        stu = f.student()
        services.assign_supervisors(actor=self.admin, student=stu, university_supervisor=f.university_supervisor())
        services.assign_supervisors(actor=self.admin, student=stu, university_supervisor=f.university_supervisor())
        self.assertEqual(stu.supervisor_assignments.filter(is_active=True).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action='SUPERVISOR_ASSIGNED').count(), 2)

    def test_company_supervisor_must_belong_to_placement_company(self):
        parts = f.full_placement()
        with self.assertRaises(ValidationError):
            services.assign_supervisors(actor=self.admin, student=parts['student'], university_supervisor=parts['usv'],
                                        company_supervisor=f.company_supervisor())

    def test_limit_cannot_go_below_active_count(self):
        usv = f.university_supervisor(max_students=3)
        f.assign(f.student(), usv)
        f.assign(f.student(), usv)
        with self.assertRaises(ValidationError):
            services.set_max_students(actor=self.admin, supervisor=usv, max_students=1)

    def test_only_admin_assigns(self):
        with self.assertRaises(ValidationError):
            services.assign_supervisors(actor=f.user(), student=f.student(), university_supervisor=f.university_supervisor())


class TestMyProfileForEveryRole(TestCase):
    def test_every_role_opens_and_edits_own_profile(self):
        users = [f.admin_user(), f.student().user, f.university_supervisor().user, f.company_supervisor().user]
        for user in users:
            self.client.login(username=user.username, password=f.PASSWORD)
            self.assertEqual(self.client.get(reverse('profiles:my_profile')).status_code, 200, user.role)
        admin = users[0]
        self.client.login(username=admin.username, password=f.PASSWORD)
        resp = self.client.post(reverse('profiles:my_profile'), {'user-first_name': 'Nadia', 'user-last_name': 'C',
                                                                  'user-email': 'nadia@example.edu', 'user-phone': '01700'})
        self.assertRedirects(resp, reverse('profiles:my_profile'))
        admin.refresh_from_db()
        self.assertEqual(admin.email, 'nadia@example.edu')

    def test_email_must_stay_unique(self):
        other = f.user(email='taken@example.edu')
        me = f.admin_user()
        self.client.login(username=me.username, password=f.PASSWORD)
        resp = self.client.post(reverse('profiles:my_profile'), {'user-first_name': 'A', 'user-last_name': 'B',
                                                                  'user-email': other.email, 'user-phone': ''})
        self.assertContains(resp, 'Another account already uses this email')
