"""Weekly tasks, submissions, late marking and reviews (STU-UR4, USV-UR3, CSV-UR3, BR3, Q5–Q7)."""

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core import ai
from apps.core.models import AISummary, Semester
from apps.internships.models import Placement
from apps.meetings.models import CalendarEvent
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.profiles.access import company_of, is_assigned_university_supervisor

from .models import Task, TaskReview, TaskSubmission


def semester_for(placement):
    return placement.internship.semester or Semester.objects.filter(is_current=True).first()


@transaction.atomic
def assign_task(*, actor, placements, title, instructions, deadline):
    """University supervisor assigns a task with a deadline to one or more students (USV-SR3.1)."""
    if not actor.is_university_supervisor:
        raise ValidationError('Only university supervisors assign tasks.')
    if deadline <= timezone.now():
        raise ValidationError({'deadline': 'The deadline must be in the future.'})
    if not placements:
        raise ValidationError({'students': 'Choose at least one student.'})
    supervisor = actor.university_supervisor_profile
    tasks = []
    for placement in placements:
        if placement.status != Placement.Status.ACTIVE or not is_assigned_university_supervisor(actor, placement.student):
            raise ValidationError(f'{placement.student.user.get_full_name()} has no active internship with you.')
        task = Task(placement=placement, assigned_by=supervisor, title=title, instructions=instructions, deadline=deadline)
        task.full_clean()
        task.save()
        CalendarEvent.objects.create(owner=placement.student.user, title=f'Deadline: {title}',
                                     event_type=CalendarEvent.EventType.DEADLINE, start_at=deadline, task=task)
        notify(placement.student.user, Notification.EventType.TASK, 'New task assigned',
               f'{actor.get_full_name()} assigned "{title}". Deadline: {timezone.localtime(deadline):%d %b %Y, %H:%M}.',
               reverse('tasks:student_tasks'))  # STU-SR9.2
        tasks.append(task)
    CalendarEvent.objects.create(owner=actor, title=f'Deadline: {title} ({len(tasks)} student{"s" if len(tasks) != 1 else ""})',
                                 event_type=CalendarEvent.EventType.DEADLINE, start_at=deadline, task=tasks[0])
    return tasks


@transaction.atomic
def submit_work(*, actor, description, task=None, file=None):
    """Student submits work for a task or a daily log (STU-SR4.1). BR3 late flag; late_rule REJECT refuses."""
    placement = Placement.objects.select_related('internship__semester', 'student__user')\
        .filter(student__user=actor, status=Placement.Status.ACTIVE).first()
    if placement is None:
        raise ValidationError('You need an active internship to submit work.')
    now = timezone.now()
    if task is not None:
        if task.placement_id != placement.pk:
            raise ValidationError('This task does not belong to your internship.')
        semester = semester_for(placement)
        if now > task.deadline and semester and semester.late_rule == Semester.LateRule.REJECT:
            raise ValidationError('The deadline has passed and late submissions are not accepted this semester.')
    submission = TaskSubmission(placement=placement, task=task, description=description, submitted_at=now)
    if file:
        submission.file = file
    submission.full_clean()
    submission.save()  # model sets is_late (BR3)
    reviewers = []
    assignment = placement.student.supervisor_assignments.filter(is_active=True)\
        .select_related('university_supervisor__user', 'company_supervisor__user').first()
    if assignment:
        reviewers.append(assignment.university_supervisor.user)
        if assignment.company_supervisor:
            reviewers.append(assignment.company_supervisor.user)
    label = f'"{task.title}"' if task else 'a daily log'
    notify_many(reviewers, Notification.EventType.TASK, 'New submission to review',
                f'{placement.student.user.get_full_name()} submitted {label}.',
                reverse('tasks:submission_detail', args=[submission.pk]), send_email=False)
    return submission


def reviewer_kind_for(actor, submission):
    """UNIVERSITY for the assigned university supervisor, COMPANY for supervisors of the placement company, else None."""
    student = submission.placement.student
    if actor.is_university_supervisor and is_assigned_university_supervisor(actor, student):
        return TaskReview.ReviewerKind.UNIVERSITY
    if actor.is_company_supervisor:
        company = company_of(actor)
        if company and submission.placement.internship.company_id == company.pk:
            return TaskReview.ReviewerKind.COMPANY
    return None


@transaction.atomic
def review_submission(*, actor, submission, rating='', comments='', ai_assisted=False):
    """Create or update the actor's review (USV-SR3.2: rating required; CSV-SR3.1: comment required, Q7)."""
    kind = reviewer_kind_for(actor, submission)
    if kind is None:
        raise ValidationError('You cannot review this submission.')
    if submission.placement.status in (Placement.Status.COMPLETED, Placement.Status.TERMINATED):
        raise ValidationError('This internship is closed; its records are read-only.')
    comments = (comments or '').strip()
    if kind == TaskReview.ReviewerKind.UNIVERSITY and not rating:
        raise ValidationError({'rating': 'Choose a rating: Good, Satisfactory or Bad.'})
    if kind == TaskReview.ReviewerKind.COMPANY and not comments:
        raise ValidationError({'comments': 'Write a comment about the work.'})
    if rating and rating not in TaskReview.Rating.values:
        raise ValidationError({'rating': 'Invalid rating.'})
    review = TaskReview.objects.filter(submission=submission, reviewer=actor).first()
    is_new = review is None
    if is_new:
        review = TaskReview(submission=submission, reviewer=actor, reviewer_kind=kind)
    review.rating = rating
    review.comments = comments
    review.comments_ai_assisted = bool(ai_assisted)
    review.full_clean()
    try:
        with transaction.atomic():
            review.save()
    except IntegrityError:
        raise ValidationError('You have already reviewed this submission.')
    student_user = submission.placement.student.user
    notify(student_user, Notification.EventType.TASK, 'New review on your work' if is_new else 'Review updated',
           f'{actor.get_full_name()} ({review.get_reviewer_kind_display()}) reviewed your submission'
           + (f': {review.get_rating_display()}.' if rating else '.'),
           reverse('tasks:submission_detail', args=[submission.pk]), send_email=False)
    return review


def create_submission_summary(*, actor, placement, start, end):
    """AI summary of a student's submissions in a period, stored as AISummary (USV-SR3.3, Q29)."""
    submissions = placement.submissions.filter(submitted_at__date__gte=start, submitted_at__date__lte=end)\
        .prefetch_related('reviews').order_by('submitted_at')
    text = ai.summarize_submissions(submissions)
    return AISummary.objects.create(
        content_type=ContentType.objects.get_for_model(Placement), object_id=placement.pk,
        summary_text=text, model_name=ai.current_model_name(), requested_by=actor,
    )
