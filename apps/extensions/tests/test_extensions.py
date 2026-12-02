"""Extension approval (BR4, Q10, Q11, STU-SR9.2)."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.core.tests import factories as f
from apps.extensions import services
from apps.extensions.models import ExtensionRequest
from apps.notifications.models import Notification
from apps.reports.models import AuditEvent


class TestExtensions(TestCase):
    def setUp(self):
        self.parts = f.full_placement()
        self.placement = self.parts['placement']
        self.student = self.parts['student'].user
        self.admin = f.admin_user()

    def request(self, days=14):
        return services.request_extension(actor=self.student, reason='Project needs more time',
                                          new_end_date=self.placement.end_date + timedelta(days=days))

    def test_new_date_must_be_later_and_one_pending(self):
        with self.assertRaises(ValidationError):
            self.request(days=0)
        self.request()
        with self.assertRaises(ValidationError):
            self.request()

    def test_admin_decides_only_after_both_opinions(self):  # BR4, Q10
        req = self.request()
        with self.assertRaises(ValidationError):
            services.decide_extension(actor=self.admin, req=req, decision='APPROVED')
        services.give_opinion(actor=self.parts['usv'].user, req=req, opinion='RECOMMEND')
        with self.assertRaises(ValidationError):
            services.give_opinion(actor=self.parts['usv'].user, req=req, opinion='RECOMMEND')  # one per role
        with self.assertRaises(ValidationError):
            services.decide_extension(actor=self.admin, req=req, decision='APPROVED')
        services.give_opinion(actor=self.parts['csv'].user, req=req, opinion='NOT_RECOMMEND', comments='Busy season')
        with self.assertRaises(ValidationError):
            services.decide_extension(actor=self.parts['usv'].user, req=req, decision='APPROVED')
        services.decide_extension(actor=self.admin, req=req, decision='APPROVED', remarks='OK')
        req.refresh_from_db()
        self.placement.refresh_from_db()
        self.assertEqual(req.status, ExtensionRequest.Status.APPROVED)
        self.assertEqual(self.placement.end_date, req.new_end_date)  # Q11
        self.assertTrue(AuditEvent.objects.filter(action='EXTENSION_APPROVED').exists())
        self.assertTrue(Notification.objects.filter(recipient=self.student, title='Extension approved').exists())

    def test_outsiders_cannot_give_opinion_or_view(self):
        req = self.request()
        with self.assertRaises(ValidationError):
            services.give_opinion(actor=f.university_supervisor().user, req=req, opinion='RECOMMEND')
        other = f.student()
        self.client.login(username=other.user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('extensions:extension_detail', args=[req.pk])).status_code, 404)

    def test_rejection_keeps_end_date(self):
        req = self.request()
        services.give_opinion(actor=self.parts['usv'].user, req=req, opinion='RECOMMEND')
        services.give_opinion(actor=self.parts['csv'].user, req=req, opinion='RECOMMEND')
        old_end = self.placement.end_date
        services.decide_extension(actor=self.admin, req=req, decision='REJECTED')
        self.placement.refresh_from_db()
        self.assertEqual(self.placement.end_date, old_end)
