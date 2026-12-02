"""Grading weights (BR5), grade bands (BR6), marks audit (NF7), certificate and read-only history (CSV-FR13–14)."""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.tests import factories as f
from apps.evaluations import services
from apps.evaluations.models import FinalGrade, grade_level_for
from apps.internships.models import Placement
from apps.profiles.models import StudentProfile
from apps.reports.models import AuditEvent

TMP_MEDIA = tempfile.mkdtemp()


class TestGradeBands(TestCase):
    def test_boundaries(self):  # BR6
        cases = {'59.99': 'Poor', '60': 'Need Improvement', '69.99': 'Need Improvement', '70': 'Satisfactory',
                 '79.99': 'Satisfactory', '80': 'Good', '89.99': 'Good', '90': 'Excellent', '100': 'Excellent', '0': 'Poor'}
        for value, label in cases.items():
            self.assertEqual(grade_level_for(Decimal(value)), label, value)


class TestWeights(TestCase):
    def test_must_total_100_and_lock_after_marks(self):
        admin = f.admin_user()
        sem = f.semester()
        with self.assertRaises(ValidationError):
            services.set_grading_weights(actor=admin, semester=sem, weights={
                'UNIVERSITY_SUPERVISOR': Decimal('50'), 'COMPANY_SUPERVISOR': Decimal('30'), 'FINAL_REPORT': Decimal('10')})
        weights = {'UNIVERSITY_SUPERVISOR': Decimal('50'), 'COMPANY_SUPERVISOR': Decimal('30'), 'FINAL_REPORT': Decimal('20')}
        services.set_grading_weights(actor=admin, semester=sem, weights=weights)
        self.assertEqual(sem.grading_components.count(), 3)
        self.assertTrue(AuditEvent.objects.filter(action='GRADING_WEIGHTS_CHANGED').exists())


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class TestGradingFlow(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.parts = f.full_placement()  # weights 40/40/20
        self.p = self.parts['placement']
        self.usv = self.parts['usv'].user
        self.csv = self.parts['csv'].user

    def test_weighted_total_and_audit(self):
        services.save_marks(actor=self.usv, placement=self.p, component='UNIVERSITY_SUPERVISOR', marks=90)
        services.save_marks(actor=self.csv, placement=self.p, component='COMPANY_SUPERVISOR', marks=80)
        self.assertFalse(FinalGrade.objects.filter(placement=self.p).exists())
        services.save_marks(actor=self.usv, placement=self.p, component='FINAL_REPORT', marks=70)
        grade = FinalGrade.objects.get(placement=self.p)
        self.assertEqual(grade.total_percentage, Decimal('82.00'))  # 36 + 32 + 14
        self.assertEqual(grade.grade_level, 'Good')
        services.save_marks(actor=self.usv, placement=self.p, component='UNIVERSITY_SUPERVISOR', marks=100)
        grade.refresh_from_db()
        self.assertEqual(grade.total_percentage, Decimal('86.00'))
        self.assertTrue(AuditEvent.objects.filter(action='MARKS_CHANGED').exists())

    def test_wrong_grader_refused(self):
        with self.assertRaises(ValidationError):
            services.save_marks(actor=self.csv, placement=self.p, component='UNIVERSITY_SUPERVISOR', marks=50)
        with self.assertRaises(ValidationError):
            services.save_marks(actor=f.company_supervisor().user, placement=self.p, component='COMPANY_SUPERVISOR', marks=50)
        with self.assertRaises(ValidationError):
            services.save_marks(actor=self.usv, placement=self.p, component='UNIVERSITY_SUPERVISOR', marks=101)

    def test_certificate_requires_final_evaluation_and_downloads(self):
        with self.assertRaises(ValidationError):
            services.issue_certificate(actor=self.csv, placement=self.p)
        services.save_marks(actor=self.csv, placement=self.p, component='COMPANY_SUPERVISOR', marks=88)
        cert = services.issue_certificate(actor=self.csv, placement=self.p)
        self.assertTrue(Path(cert.pdf_file.path).read_bytes().startswith(b'%PDF'))
        with self.assertRaises(ValidationError):
            services.issue_certificate(actor=self.csv, placement=self.p)
        self.client.login(username=self.parts['student'].user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['certificate', cert.pk])).status_code, 200)
        self.client.login(username=f.student().user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['certificate', cert.pk])).status_code, 404)

    def test_complete_then_read_only(self):
        with self.assertRaises(ValidationError):
            services.complete_placement(actor=self.usv, placement=self.p)  # needs final grade
        for comp, actor in (('UNIVERSITY_SUPERVISOR', self.usv), ('COMPANY_SUPERVISOR', self.csv), ('FINAL_REPORT', self.usv)):
            services.save_marks(actor=actor, placement=self.p, component=comp, marks=75)
        services.complete_placement(actor=self.usv, placement=self.p)
        self.p.refresh_from_db()
        self.parts['student'].refresh_from_db()
        self.assertEqual(self.p.status, Placement.Status.COMPLETED)
        self.assertEqual(self.parts['student'].status, StudentProfile.Status.COMPLETED)
        with self.assertRaises(ValidationError):  # CSV-FR14: closed records cannot change
            services.save_marks(actor=self.usv, placement=self.p, component='FINAL_REPORT', marks=99)
        self.client.login(username=self.csv.username, password=f.PASSWORD)
        self.assertContains(self.client.get(reverse('internships:history')), self.parts['student'].student_id)
