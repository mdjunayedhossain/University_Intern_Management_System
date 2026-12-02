"""
Database backups (ADM-SR7.3, NF10, D-006). PostgreSQL: ``pg_dump`` (path from PG_DUMP_PATH).
SQLite (development): the built-in online backup API. Keeps the newest BACKUP_KEEP files (Q21).
Schedule ``manage.py run_backup`` daily with Windows Task Scheduler or cron.
"""

import logging
import os
import sqlite3
import subprocess

from django.conf import settings
from django.db import connection
from django.utils import timezone

from .models import BackupJob

logger = logging.getLogger(__name__)


def _prune(directory, suffix):
    files = sorted((f for f in directory.glob(f'uims-backup-*{suffix}')), key=lambda f: f.stat().st_mtime, reverse=True)
    from apps.core.site import site_settings
    for old in files[site_settings().backup_keep:]:
        old.unlink(missing_ok=True)


def run_backup(triggered_by=None):
    """Create a backup and record a BackupJob (FAILED with notes on any error)."""
    job = BackupJob.objects.create(triggered_by=triggered_by, status=BackupJob.Status.RUNNING)
    directory = settings.BACKUP_DIR
    stamp = timezone.localtime().strftime('%Y%m%d-%H%M%S')
    try:
        directory.mkdir(parents=True, exist_ok=True)
        db = settings.DATABASES['default']
        if connection.vendor == 'postgresql':
            target = directory / f'uims-backup-{stamp}.dump'
            env = dict(os.environ, PGPASSWORD=db.get('PASSWORD', ''))
            cmd = [settings.PG_DUMP_PATH, '-h', db.get('HOST') or 'localhost', '-p', str(db.get('PORT') or 5432),
                   '-U', db.get('USER', ''), '-F', 'c', '-f', str(target), db['NAME']]
            result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=1800)
            if result.returncode != 0:
                raise RuntimeError((result.stderr or 'pg_dump failed').strip()[:1000])
            suffix = '.dump'
        elif connection.vendor == 'sqlite':
            target = directory / f'uims-backup-{stamp}.sqlite3'
            source = sqlite3.connect(str(db['NAME']))
            dest = sqlite3.connect(str(target))
            with dest:
                source.backup(dest)
            dest.close()
            source.close()
            suffix = '.sqlite3'
        else:
            raise RuntimeError(f'Backups are not supported for the {connection.vendor} database.')
        job.status = BackupJob.Status.SUCCESS
        job.storage_path = str(target)
        job.notes = f'{target.stat().st_size / 1024:.1f} KB'
        _prune(directory, suffix)
    except FileNotFoundError:
        logger.exception('Backup tool not found')
        job.status = BackupJob.Status.FAILED
        job.notes = 'pg_dump was not found. Install the PostgreSQL client tools or set PG_DUMP_PATH in .env.'
    except Exception as exc:  # record every failure on the job (NF10)
        logger.exception('Backup failed')
        job.status = BackupJob.Status.FAILED
        job.notes = str(exc)[:1000] or exc.__class__.__name__
    job.completed_at = timezone.now()
    job.save(update_fields=['status', 'storage_path', 'notes', 'completed_at'])
    return job
