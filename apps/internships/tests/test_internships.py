"""Posts, search, applications, selection, placements (STU-UR3, CSV-UR2, BR2, BR9, Q24, Q30)."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.tests import factories as f
from apps.internships import selectors, services
from apps.internships.models import Application, Internship, Placement
from apps.profiles.models import Company, StudentProfile


class TestSearch(TestCase):
    def test_only_open_posts_of_approved_companies(self):
        visible = f.internship(title='Visible')
        f.internship(title='Draft', status=Internship.Status.DRAFT)
        f.internship(title='Closed', status=Internship.Status.CLOSED)
        f.internship(title='Pending company', comp=f.company(access=Company.AccessStatus.PENDING))
        f.internship(title='Expired', application_deadline=timezone.localdate() - timedelta(days=1))
        self.assertEqual(list(selectors.open_internships()), [visible])

    def test_filters_combine(self):
        a = f.internship(field='Data', location='Dhaka', duration_weeks=8)
        f.internship(field='Data', location='Remote', duration_weeks=8)
        f.internship(field='Web', location='Dhaka', duration_weeks=8)
        self.assertEqual(list(selectors.search_internships(field='Data', location='Dhaka', duration=8)), [a])
        self.assertEqual(list(selectors.search_internships(company=a.company.name)), [a])
        self.assertEqual(selectors.search_internships(q='REST services').count(), 3)


class TestApplications(TestCase):
    def setUp(self):
        self.csv = f.company_supervisor()
        self.intern = f.internship(comp=self.csv.company, posted_by=self.csv, slots=1)
        self.student = f.student()

    def test_apply_once_with_match_score(self):
        app = services.apply(actor=self.student.user, internship=self.intern)
        self.assertIsNotNone(app.match_score)
        with self.assertRaises(ValidationError):
            services.apply(actor=self.student.user, internship=self.intern)

    def test_cannot_apply_when_already_placed(self):  # BR2
        f.placement(stu=self.student)
        with self.assertRaises(ValidationError):
            services.apply(actor=self.student.user, internship=self.intern)

    def test_withdraw_only_open_statuses(self):
        app = services.apply(actor=self.student.user, internship=self.intern)
        services.withdraw_application(actor=self.student.user, application=app)
        app.refresh_from_db()
        self.assertEqual(app.status, Application.Status.WITHDRAWN)
        with self.assertRaises(ValidationError):
            services.withdraw_application(actor=self.student.user, application=app)

    def test_select_creates_placement_and_withdraws_others(self):  # Q24, BR9
        other = services.apply(actor=self.student.user, internship=f.internship())
        app = services.apply(actor=self.student.user, internship=self.intern)
        with self.assertRaises(ValidationError):
            services.decide_application(actor=self.csv.user, application=app, action='select')  # shortlist first
        services.decide_application(actor=self.csv.user, application=app, action='shortlist')
        placement = services.decide_application(actor=self.csv.user, application=app, action='select')
        self.assertIsInstance(placement, Placement)
        self.student.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.student.status, StudentProfile.Status.ACTIVE)
        self.assertEqual(other.status, Application.Status.WITHDRAWN)

    def test_slots_limit(self):  # Q30
        apps = []
        for _ in range(2):
            stu = f.student()
            a = services.apply(actor=stu.user, internship=self.intern)
            services.decide_application(actor=self.csv.user, application=a, action='shortlist')
            apps.append(a)
        services.decide_application(actor=self.csv.user, application=apps[0], action='select')
        with self.assertRaises(ValidationError):
            services.decide_application(actor=self.csv.user, application=apps[1], action='select')

    def test_other_company_cannot_decide_or_see(self):
        app = services.apply(actor=self.student.user, internship=self.intern)
        stranger = f.company_supervisor()
        with self.assertRaises(ValidationError):
            services.decide_application(actor=stranger.user, application=app, action='shortlist')
        self.client.login(username=stranger.user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('internships:application_detail', args=[app.pk])).status_code, 404)

    def test_student_sees_only_own_applications(self):
        mine = services.apply(actor=self.student.user, internship=self.intern)
        theirs = f.application()
        self.client.login(username=self.student.user.username, password=f.PASSWORD)
        resp = self.client.get(reverse('internships:my_applications'))
        self.assertContains(resp, mine.internship.title)
        self.assertEqual(self.client.post(reverse('internships:withdraw', args=[theirs.pk])).status_code, 404)

    def test_applicant_filters(self):
        self.student.cgpa = 3
        self.student.save()
        a = services.apply(actor=self.student.user, internship=self.intern)
        low = f.student(skills='painting')
        low.cgpa = 2
        low.save()
        services.apply(actor=low.user, internship=self.intern)
        self.client.login(username=self.csv.user.username, password=f.PASSWORD)
        resp = self.client.get(reverse('internships:company_applicants'), {'skills': 'python', 'cgpa_max': '4'})
        self.assertContains(resp, self.student.user.get_full_name())
        self.assertNotContains(resp, low.user.get_full_name())
        self.assertEqual(a.internship, self.intern)


class TestPostsAndPlacementStatus(TestCase):
    def test_post_transitions(self):
        csv = f.company_supervisor()
        intern = Internship(title='T', description='d', requirements='r', field='F', location='L', duration_weeks=4)
        intern = services.save_internship(actor=csv.user, internship=intern)
        self.assertEqual(intern.status, Internship.Status.DRAFT)
        services.change_internship_status(actor=csv.user, internship=intern, status=Internship.Status.OPEN)
        f.application(intern=intern)
        with self.assertRaises(ValidationError):
            services.change_internship_status(actor=csv.user, internship=intern, status=Internship.Status.DRAFT)
        services.change_internship_status(actor=csv.user, internship=intern, status=Internship.Status.CLOSED)
        with self.assertRaises(ValidationError):
            services.change_internship_status(actor=csv.user, internship=intern, status=Internship.Status.OPEN)

    def test_on_hold_syncs_student_status(self):
        parts = f.full_placement()
        p = parts['placement']
        with self.assertRaises(ValidationError):
            services.change_placement_status(actor=parts['usv'].user, placement=p, status='ON_HOLD', reason='')
        services.change_placement_status(actor=parts['usv'].user, placement=p, status='ON_HOLD', reason='Sick leave')
        parts['student'].refresh_from_db()
        self.assertEqual(parts['student'].status, StudentProfile.Status.ON_HOLD)
        with self.assertRaises(ValidationError):  # only admin terminates
            services.change_placement_status(actor=parts['usv'].user, placement=p, status='TERMINATED', reason='x')
        services.change_placement_status(actor=f.admin_user(), placement=p, status='ACTIVE')
        parts['student'].refresh_from_db()
        self.assertEqual(parts['student'].status, StudentProfile.Status.ACTIVE)
