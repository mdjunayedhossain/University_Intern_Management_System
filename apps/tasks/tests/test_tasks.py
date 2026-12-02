"""Tasks, submissions, BR3 late marking, reviews by both supervisors, AI summary."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AISummary, Semester
from apps.core.tests import factories as f
from apps.meetings.models import CalendarEvent
from apps.tasks import services
from apps.tasks.models import Task, TaskReview


class TestTasks(TestCase):
    def setUp(self):
        self.parts = f.full_placement()
        self.placement = self.parts['placement']
        self.student = self.parts['student'].user
        self.usv = self.parts['usv'].user
        self.csv = self.parts['csv'].user

    def make_task(self, days=2):
        task = services.assign_task(actor=self.usv, placements=[self.placement], title='Week 1',
                                    instructions='Do it', deadline=timezone.now() + timedelta(days=1))[0]
        Task.objects.filter(pk=task.pk).update(deadline=timezone.now() + timedelta(days=days))
        task.refresh_from_db()
        return task

    def test_assign_creates_calendar_events_and_validates_deadline(self):
        self.make_task()
        self.assertTrue(CalendarEvent.objects.filter(owner=self.student, event_type='DEADLINE').exists())
        with self.assertRaises(ValidationError):
            services.assign_task(actor=self.usv, placements=[self.placement], title='Past', instructions='',
                                 deadline=timezone.now() - timedelta(hours=1))
        with self.assertRaises(ValidationError):
            services.assign_task(actor=f.university_supervisor().user, placements=[self.placement], title='X',
                                 instructions='', deadline=timezone.now() + timedelta(days=1))

    def test_late_flag_mark_late_rule(self):  # BR3
        on_time = services.submit_work(actor=self.student, task=self.make_task(2), description='done')
        self.assertFalse(on_time.is_late)
        late = services.submit_work(actor=self.student, task=self.make_task(-1), description='late')
        self.assertTrue(late.is_late)

    def test_reject_rule_refuses_late_work(self):
        Semester.objects.filter(pk=self.parts['semester'].pk).update(late_rule=Semester.LateRule.REJECT)
        with self.assertRaises(ValidationError):
            services.submit_work(actor=self.student, task=self.make_task(-1), description='late')

    def test_daily_log_without_task(self):
        sub = services.submit_work(actor=self.student, description='Daily log')
        self.assertIsNone(sub.task)
        self.assertFalse(sub.is_late)

    def test_reviews_both_supervisors_and_rules(self):
        sub = services.submit_work(actor=self.student, description='work')
        with self.assertRaises(ValidationError):  # university rating required
            services.review_submission(actor=self.usv, submission=sub, comments='ok')
        with self.assertRaises(ValidationError):  # company comment required
            services.review_submission(actor=self.csv, submission=sub, rating='GOOD')
        services.review_submission(actor=self.usv, submission=sub, rating='GOOD', comments='Nice')
        services.review_submission(actor=self.csv, submission=sub, comments='Solid work', ai_assisted=True)
        services.review_submission(actor=self.usv, submission=sub, rating='SATISFACTORY')  # update, not duplicate
        kinds = set(TaskReview.objects.filter(submission=sub).values_list('reviewer_kind', flat=True))
        self.assertEqual(kinds, {'UNIVERSITY', 'COMPANY'})
        self.assertEqual(TaskReview.objects.filter(submission=sub).count(), 2)
        with self.assertRaises(ValidationError):
            services.review_submission(actor=f.company_supervisor().user, submission=sub, comments='x')
        self.client.login(username=self.student.username, password=f.PASSWORD)
        resp = self.client.get(reverse('tasks:submission_detail', args=[sub.pk]))
        self.assertContains(resp, 'Solid work')
        self.assertContains(resp, 'AI-assisted')

    def test_summary_and_draft_endpoints(self):
        services.submit_work(actor=self.student, description='Built the login API and wrote tests.')
        self.client.login(username=self.usv.username, password=f.PASSWORD)
        today = timezone.localdate()
        self.client.post(reverse('tasks:placement_summary', args=[self.placement.pk]),
                         {'start': today - timedelta(days=1), 'end': today})
        self.assertTrue(AISummary.objects.filter(object_id=self.placement.pk).exists())
        sub = self.placement.submissions.first()
        self.client.login(username=self.csv.username, password=f.PASSWORD)
        resp = self.client.post(reverse('tasks:api_draft_comment', args=[sub.pk]), '{"rating": "GOOD"}',
                                content_type='application/json')
        self.assertTrue(resp.json()['ok'])
        self.assertEqual(TaskReview.objects.count(), 0)  # NF5: nothing saved by AI
