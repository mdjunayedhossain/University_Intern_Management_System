"""Retry notification emails that were not delivered (NF8, D-006). Schedule every minute."""

from django.core.management.base import BaseCommand

from apps.notifications.services import send_pending_emails


class Command(BaseCommand):
    help = 'Send notification emails that are still waiting to be delivered.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=200)

    def handle(self, *args, **options):
        sent = send_pending_emails(limit=options['limit'])
        self.stdout.write(self.style.SUCCESS(f'{sent} email(s) sent.'))
