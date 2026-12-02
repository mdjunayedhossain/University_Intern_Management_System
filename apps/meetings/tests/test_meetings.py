"""Meeting requests, scheduling, responses and calendar feed (STU-UR5, USV-UR5)."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.tests import factories as f
from apps.meetings import services
from apps.meetings.links import create_link
from apps.meetings.models import CalendarEvent, Meeting, MeetingRequest


class TestMeetings(TestCase):
    def setUp(self):
        self.parts = f.full_placement()
        self.student = self.parts['student']
        self.usv = self.parts['usv'].user
        self.when = timezone.now() + timedelta(days=2)

    def schedule(self, req=None):
        return services.schedule_meeting(actor=self.usv, student=self.student, title='Check-in', scheduled_at=self.when,
                                         platform='GOOGLE_MEET', join_link='https://meet.google.com/abc-defg-hij',
                                         meeting_request=req)

    def test_link_validation(self):
        self.assertTrue(create_link('ZOOM', 'https://us02web.zoom.us/j/123'))
        for platform, link in (('ZOOM', 'http://zoom.us/j/1'), ('ZOOM', 'https://evil.com/zoom.us'),
                               ('GOOGLE_MEET', 'https://zoom.us/j/1'), ('ZOOM', '')):
            with self.assertRaises(ValidationError):
                create_link(platform, link)

    def test_request_only_to_own_supervisors(self):
        req = services.request_meeting(actor=self.student.user, supervisor=self.usv, reason='Stuck on deployment')
        self.assertEqual(req.status, MeetingRequest.Status.PENDING)
        with self.assertRaises(ValidationError):
            services.request_meeting(actor=self.student.user, supervisor=f.university_supervisor().user, reason='x')

    def test_full_flow_and_calendar(self):
        req = services.request_meeting(actor=self.student.user, supervisor=self.usv, reason='Help')
        meeting = self.schedule(req)
        req.refresh_from_db()
        self.assertEqual(req.status, MeetingRequest.Status.SCHEDULED)
        self.assertEqual(CalendarEvent.objects.filter(meeting=meeting).count(), 2)
        with self.assertRaises(ValidationError):
            services.respond(actor=self.student.user, meeting=meeting, accept=False, note='')
        services.respond(actor=self.student.user, meeting=meeting, accept=False, note='Thursday is better')
        services.reschedule(actor=self.usv, meeting=meeting, scheduled_at=self.when + timedelta(days=1))
        services.respond(actor=self.student.user, meeting=meeting, accept=True)
        meeting.refresh_from_db()
        self.assertEqual(meeting.status, Meeting.Status.CONFIRMED)
        services.close_meeting(actor=self.usv, meeting=meeting, status=Meeting.Status.COMPLETED)

        self.client.login(username=self.student.user.username, password=f.PASSWORD)
        start = (self.when - timedelta(days=3)).date()
        resp = self.client.get(reverse('meetings:api_events'), {'start': start, 'end': start + timedelta(days=10)})
        self.assertEqual([e['title'] for e in resp.json()['data']], ['Check-in'])

    def test_supervisor_cannot_schedule_with_strangers_or_in_past(self):
        with self.assertRaises(ValidationError):
            services.schedule_meeting(actor=self.usv, student=f.student(), title='x', scheduled_at=self.when,
                                      platform='ZOOM', join_link='https://zoom.us/j/1')
        with self.assertRaises(ValidationError):
            services.schedule_meeting(actor=self.usv, student=self.student, title='x',
                                      scheduled_at=timezone.now() - timedelta(hours=1),
                                      platform='ZOOM', join_link='https://zoom.us/j/1')

    def test_feed_only_own_events_and_other_student_404(self):
        meeting = self.schedule()
        other = f.student()
        self.client.login(username=other.user.username, password=f.PASSWORD)
        self.assertEqual(self.client.get(reverse('meetings:meeting_detail', args=[meeting.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('meetings:api_events')).json()['data'], [])

    def test_cancel_removes_calendar_events(self):
        meeting = self.schedule()
        services.close_meeting(actor=self.usv, meeting=meeting, status=Meeting.Status.CANCELLED)
        self.assertFalse(CalendarEvent.objects.filter(meeting=meeting).exists())
