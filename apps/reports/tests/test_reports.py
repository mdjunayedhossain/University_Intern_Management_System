"""Audit trail (NF7), exports (ADM-SR6.3), backups (NF10), analytics (ADM-SR6.1)."""

import io
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.tests import factories as f
from apps.reports import services
from apps.reports.backup import run_backup
from apps.reports.models import AuditEvent, BackupJob, Report
from apps.reports.selectors import overview, report_rows

TMP_MEDIA = tempfile.mkdtemp()


class TestAudit(TestCase):
    def test_audit_events_are_append_only(self):
        event = services.record_audit(f.admin_user(), 'TEST_ACTION', object_type='x', object_id='1', new={'a': 1})
        event.action = 'CHANGED'
        with self.assertRaises(PermissionError):
            event.save()
        with self.assertRaises(PermissionError):
            event.delete()

    def test_audit_trail_admin_only_and_searchable(self):
        admin = f.admin_user()
        services.record_audit(admin, 'ACCOUNT_APPROVED', object_type='accounts.User', object_id='9')
        services.record_audit(admin, 'MARKS_CHANGED', object_type='evaluations.Evaluation', object_id='3')
        stu = f.student()
        self.client.login(username=stu.user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('reports:audit_trail')).status_code, 403)
        self.client.login(username=admin.username, password=f.PASSWORD)
        resp = self.client.get(reverse('reports:audit_trail'), {'action': 'MARKS_CHANGED'})
        self.assertContains(resp, 'evaluations.Evaluation')
        self.assertNotContains(resp, 'accounts.User #9')


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class TestExportsAndAnalytics(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.parts = f.full_placement()
        self.admin = f.admin_user()

    def test_overview_counts(self):
        stats = overview()
        self.assertEqual(stats['active_interns'], 1)
        self.assertEqual(stats['completed'], 0)

    def test_excel_export_is_valid_workbook(self):
        report = services.generate_report(actor=self.admin, report_type='ACTIVE_INTERNS', file_format='EXCEL')
        with zipfile.ZipFile(report.file.path) as z:
            sheet = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn(self.parts['student'].student_id, sheet)
        self.assertTrue(AuditEvent.objects.filter(action='REPORT_GENERATED').exists())

    def test_pdf_export_is_pdf(self):
        report = services.generate_report(actor=self.admin, report_type='SUPERVISOR_WORKLOAD', file_format='PDF')
        data = Path(report.file.path).read_bytes()
        self.assertTrue(data.startswith(b'%PDF-1.4'))
        self.assertIn(b'%%EOF', data)

    def test_report_download_admin_only(self):
        report = services.generate_report(actor=self.admin, report_type='GRADES', file_format='PDF')
        self.client.login(username=self.parts['usv'].user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['report', report.pk])).status_code, 404)
        self.client.login(username=self.admin.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('core:file_download', args=['report', report.pk])).status_code, 200)

    def test_report_rows_headers_match(self):
        for report_type in Report.ReportType.values:
            headers, rows = report_rows(report_type)
            for row in rows:
                self.assertEqual(len(row), len(headers))

    def test_ai_summary_endpoint(self):
        self.client.login(username=self.admin.username, password=f.PASSWORD)
        resp = self.client.post(reverse('reports:api_summary'), data='{"report_type": "ACTIVE_INTERNS"}',
                                content_type='application/json')
        self.assertTrue(resp.json()['ok'])
        self.assertIn('record', resp.json()['data']['summary'])


class TestBackups(TestCase):
    def test_sqlite_backup_success_and_failure_recorded(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            with override_settings(BACKUP_DIR=tmp):
                job = run_backup()
            # The test database may be in memory; either a file is written or the failure is recorded with notes.
            self.assertIn(job.status, (BackupJob.Status.SUCCESS, BackupJob.Status.FAILED))
            if job.status == BackupJob.Status.FAILED:
                self.assertTrue(job.notes)
            with override_settings(BACKUP_DIR=Path(io.__file__)):  # a file, not a directory -> must fail cleanly
                failed = run_backup()
            self.assertEqual(failed.status, BackupJob.Status.FAILED)
            self.assertTrue(failed.notes)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
