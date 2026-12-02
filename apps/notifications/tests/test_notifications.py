"""Dashboard + email notifications (STU-UR9, NF8) and the alerts page (STU-SR9.3)."""

from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.tests import factories as f
from apps.notifications import services
from apps.notifications.models import Notification


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TestNotify(TestCase):
    def test_notify_creates_row_and_emails_after_commit(self):
        u = f.user()
        with self.captureOnCommitCallbacks(execute=True):
            n = services.notify(u, Notification.EventType.TASK, 'New task assigned', 'Week 1', '/tasks/')
        n.refresh_from_db()
        self.assertIsNotNone(n.emailed_at)
        self.assertEqual(mail.outbox[0].subject, '[UIMS] New task assigned')

    def test_reserved_test_domains_are_not_emailed(self):
        u = f.user(email='demo@demo.uims.local')
        with self.captureOnCommitCallbacks(execute=True):
            n = services.notify(u, Notification.EventType.TASK, 'T', 'M')
        self.assertFalse(n.send_email)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(services.is_deliverable('someone@gmail.com'))

    def test_failed_email_is_retried_by_command(self):
        u = f.user()
        with mock.patch('apps.notifications.emails.EmailMultiAlternatives.send', side_effect=OSError('smtp down')):
            with self.captureOnCommitCallbacks(execute=True):
                n = services.notify(u, Notification.EventType.TASK, 'T', 'M')
        n.refresh_from_db()
        self.assertIsNone(n.emailed_at)
        self.assertEqual(services.send_pending_emails(), 1)
        n.refresh_from_db()
        self.assertIsNotNone(n.emailed_at)


class TestAlertsPage(TestCase):
    def setUp(self):
        self.user = f.user()
        self.other = f.user()
        self.mine = Notification.objects.create(recipient=self.user, title='Mine', message='m', link='/dashboard/')
        self.theirs = Notification.objects.create(recipient=self.other, title='Theirs', message='t')
        self.client.login(username=self.user.username, password=f.PASSWORD)

    def test_lists_only_own_notifications(self):
        resp = self.client.get(reverse('notifications:list'))
        self.assertContains(resp, 'Mine')
        self.assertNotContains(resp, 'Theirs')

    def test_cannot_open_or_mark_others(self):
        self.assertEqual(self.client.get(reverse('notifications:open', args=[self.theirs.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('notifications:mark_read', args=[self.theirs.pk])).status_code, 404)

    def test_open_marks_read_and_redirects(self):
        resp = self.client.get(reverse('notifications:open', args=[self.mine.pk]))
        self.assertRedirects(resp, '/dashboard/', fetch_redirect_response=False)
        self.mine.refresh_from_db()
        self.assertTrue(self.mine.is_read)

    def test_mark_all_and_unread_api(self):
        self.assertEqual(self.client.get(reverse('notifications:api_unread')).json()['data']['unread'], 1)
        self.client.post(reverse('notifications:mark_all'))
        self.assertEqual(self.client.get(reverse('notifications:api_unread')).json()['data']['unread'], 0)
        self.other.notifications.update(is_read=False)
        self.assertFalse(Notification.objects.get(pk=self.theirs.pk).is_read)
