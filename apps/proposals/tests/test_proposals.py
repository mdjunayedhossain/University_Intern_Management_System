"""Proposal cycle (STU-UR2, USV-UR2, STU-SR9.1, Q8)."""

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.tests import factories as f
from apps.notifications.models import Notification
from apps.proposals import services
from apps.proposals.models import ProjectProposal


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TestProposalCycle(TestCase):
    def setUp(self):
        self.parts = f.full_placement()
        self.student = self.parts['student']
        self.usv = self.parts['usv'].user

    def submit(self, **kw):
        return services.submit_proposal(actor=self.student.user, title=kw.get('title', 'Plan'), description='Details',
                                        previous=kw.get('previous'))

    def test_requires_supervisor(self):  # Q8
        lonely = f.student()
        with self.assertRaises(ValidationError):
            services.submit_proposal(actor=lonely.user, title='T', description='D')

    def test_full_cycle_with_revision_versioning(self):
        p1 = self.submit()
        with self.assertRaises(ValidationError):
            self.submit()  # one pending at a time
        with self.assertRaises(ValidationError):  # comment required
            services.review_proposal(actor=self.usv, proposal=p1, decision='REVISION', comments='')
        with self.captureOnCommitCallbacks(execute=True):
            services.review_proposal(actor=self.usv, proposal=p1, decision='REVISION', comments='Add a timeline.')
        p2 = self.submit(previous=p1, title='Plan v2')
        self.assertEqual((p2.version, p2.previous_version), (2, p1))
        with self.assertRaises(ValidationError):
            self.submit(previous=p1)  # revise once
        with self.captureOnCommitCallbacks(execute=True):
            services.review_proposal(actor=self.usv, proposal=p2, decision='APPROVED')
        p2.refresh_from_db()
        self.assertEqual(p2.status, ProjectProposal.Status.APPROVED)
        titles = list(Notification.objects.filter(recipient=self.student.user).values_list('title', flat=True))
        self.assertIn('Proposal needs revision', titles)
        self.assertIn('Proposal approved', titles)
        self.assertEqual(len([m for m in mail.outbox if self.student.user.email in m.to]), 2)
        with self.assertRaises(ValidationError):
            self.submit()  # already approved

    def test_only_assigned_supervisor_reviews(self):
        p = self.submit()
        with self.assertRaises(ValidationError):
            services.review_proposal(actor=f.university_supervisor().user, proposal=p, decision='APPROVED')
        other = f.university_supervisor().user
        self.client.login(username=other.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('proposals:proposal_detail', args=[p.pk])).status_code, 404)

    def test_review_view(self):
        p = self.submit()
        self.client.login(username=self.usv.username, password=f.PASSWORD)
        self.client.post(reverse('proposals:review', args=[p.pk]), {'decision': 'REJECTED', 'comments': 'Out of scope'})
        p.refresh_from_db()
        self.assertEqual(p.status, ProjectProposal.Status.REJECTED)
