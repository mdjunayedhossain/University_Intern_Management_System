"""Daily database backup (NF10). Schedule with Windows Task Scheduler or cron, e.g. every day at 02:00."""

from django.core.management.base import BaseCommand

from apps.reports.backup import run_backup
from apps.reports.services import record_audit


class Command(BaseCommand):
    help = 'Back up the UIMS database into BACKUP_DIR and record a BackupJob.'

    def handle(self, *args, **options):
        job = run_backup(triggered_by=None)
        record_audit(None, 'BACKUP_RUN', job, new={'status': job.status, 'automatic': True})
        if job.status == job.Status.SUCCESS:
            self.stdout.write(self.style.SUCCESS(f'Backup saved to {job.storage_path}'))
        else:
            self.stderr.write(self.style.ERROR(f'Backup failed: {job.notes}'))
