"""Semesters, announcements and public intern stories (ADM-SR4.1, ADM-SR1.2, STU-UR8, NF11)."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.reports.services import record_audit

from .models import Announcement, PublicInternStory, Semester


@transaction.atomic
def save_semester(*, actor, semester, request=None):
    """Create/update a semester. Only one semester can be current (ADM-SR4.1)."""
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin manages semesters.')
    is_new = semester.pk is None
    old = None
    if not is_new:
        stored = Semester.objects.select_for_update().get(pk=semester.pk)
        old = {'name': stored.name, 'start_date': stored.start_date, 'end_date': stored.end_date,
               'late_rule': stored.late_rule, 'is_current': stored.is_current}
    else:
        semester.created_by = actor
    semester.full_clean()
    if semester.is_current:
        Semester.objects.select_for_update().filter(is_current=True).exclude(pk=semester.pk).update(is_current=False)
    semester.save()
    record_audit(actor, 'SEMESTER_CREATED' if is_new else 'SEMESTER_CHANGED', semester, old=old,
                 new={'name': semester.name, 'start_date': semester.start_date, 'end_date': semester.end_date,
                      'late_rule': semester.late_rule, 'is_current': semester.is_current}, request=request)
    return semester


@transaction.atomic
def save_announcement(*, actor, announcement):
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin manages announcements.')
    if announcement.pk is None:
        announcement.published_by = actor
    announcement.full_clean()
    announcement.save()
    return announcement


def announcements_for(user):
    audience = {'STUDENT': 'STUDENTS', 'UNIVERSITY_SUPERVISOR': 'UNIVERSITY_SUPERVISORS',
                'COMPANY_SUPERVISOR': 'COMPANY_SUPERVISORS'}.get(user.role)
    qs = Announcement.objects.filter(is_published=True)
    if user.is_uims_admin:
        return qs
    return qs.filter(audience__in=[Announcement.Audience.ALL, audience])


@transaction.atomic
def save_story(*, actor, story):
    """Student writes about an internship they had (Q15). Company must be one the student was placed at."""
    student = actor.student_profile
    if story.pk and story.student_id != student.pk:
        raise ValidationError('You can only edit your own story.')
    if not student.placements.filter(internship__company=story.company).exists():
        raise ValidationError({'company': 'Choose a company where you did your internship.'})
    story.student = student
    if story.is_visible and story.published_at is None:
        story.published_at = timezone.now()
    story.full_clean()
    story.save()
    return story


@transaction.atomic
def set_story_hidden(*, actor, story, hidden, request=None):
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin can hide stories.')
    story.is_hidden_by_admin = hidden
    story.save(update_fields=['is_hidden_by_admin'])
    record_audit(actor, 'STORY_HIDDEN' if hidden else 'STORY_SHOWN', story, new={'hidden': hidden}, request=request)
    return story


def public_stories(q=''):
    """
    Stories for the public page with privacy applied (NF11): name, story and company only;
    email, phone and CGPA appear only when the student opted in. Returns plain dicts, never models.
    """
    from django.db.models import Q

    qs = PublicInternStory.objects.filter(is_visible=True, is_hidden_by_admin=False, student__user__is_active=True,
                                          company__access_status='APPROVED')\
        .select_related('student__user', 'student__department', 'company')
    if q:
        qs = qs.filter(Q(company__name__icontains=q) | Q(company__industry__icontains=q) | Q(title__icontains=q)
                       | Q(experience_text__icontains=q))
    stories = []
    for s in qs:
        student = s.student
        item = {'title': s.title, 'text': s.experience_text, 'company': s.company.name, 'field': s.company.industry,
                'name': student.user.get_full_name() or student.user.username, 'department': student.department.code,
                'published_at': s.published_at or s.created_at}
        if student.public_profile_opt_in:
            item.update({'email': student.user.email, 'phone': student.user.phone, 'cgpa': student.cgpa})
        stories.append(item)
    return stories
