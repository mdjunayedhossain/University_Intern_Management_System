"""Project proposal cycle (STU-UR2, USV-UR2, STU-SR9.1, Q8)."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from apps.core.selectors import current_placement
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.profiles.access import is_assigned_university_supervisor
from apps.profiles.models import StudentProfile

from .models import ProjectProposal, ProposalReview

S = ProjectProposal.Status


def active_supervisor(student):
    assignment = student.supervisor_assignments.filter(is_active=True).select_related('university_supervisor__user').first()
    return assignment.university_supervisor if assignment else None


def submit_block_reason(student):
    if active_supervisor(student) is None:
        return 'You can submit a proposal after the admin assigns your university supervisor.'  # Q8
    if student.proposals.filter(status=S.PENDING).exists():
        return 'Your proposal is waiting for the supervisor\'s decision.'
    if student.proposals.filter(status=S.APPROVED).exists():
        return 'Your proposal is already approved.'
    if student.proposals.filter(status=S.REVISION, next_version__isnull=True).exists():
        return 'Your supervisor asked for a revision. Submit a revised version of that proposal.'
    return None


@transaction.atomic
def submit_proposal(*, actor, title, description, file=None, previous=None):
    """New proposal, or a revised version of a proposal that needs revision (new row, version + 1)."""
    student = StudentProfile.objects.select_for_update().get(user=actor)
    if previous is not None:
        previous = ProjectProposal.objects.select_for_update().get(pk=previous.pk)
        if previous.student_id != student.pk:
            raise ValidationError('You can only revise your own proposal.')
        if previous.status != S.REVISION or hasattr(previous, 'next_version'):
            raise ValidationError('Only a proposal that needs revision can be resubmitted, once.')
        if active_supervisor(student) is None:
            raise ValidationError('You have no active university supervisor.')
    else:
        reason = submit_block_reason(student)
        if reason:
            raise ValidationError(reason)
    proposal = ProjectProposal(
        student=student, placement=current_placement(student), previous_version=previous,
        version=(previous.version + 1) if previous else 1, title=title, description=description, status=S.PENDING,
    )
    if file:
        proposal.file = file
    elif previous is not None and previous.file:
        proposal.file = previous.file.name  # keep the earlier file when no new one is uploaded
    proposal.full_clean()
    proposal.save()
    supervisor = active_supervisor(student)
    notify(supervisor.user, Notification.EventType.PROPOSAL,
           'Proposal to review' if previous is None else 'Revised proposal to review',
           f'{student.user.get_full_name()} submitted "{proposal.title}" (version {proposal.version}).',
           reverse('proposals:proposal_detail', args=[proposal.pk]), send_email=False)
    return proposal


DECISION_STATUS = {
    ProposalReview.Decision.APPROVED: S.APPROVED,
    ProposalReview.Decision.REJECTED: S.REJECTED,
    ProposalReview.Decision.REVISION: S.REVISION,
}


@transaction.atomic
def review_proposal(*, actor, proposal, decision, comments=''):
    """Approve / reject / request revision (USV-SR2.2). Comment required for reject and revision."""
    proposal = ProjectProposal.objects.select_for_update().select_related('student__user').get(pk=proposal.pk)
    if not (actor.is_university_supervisor and is_assigned_university_supervisor(actor, proposal.student)):
        raise ValidationError('Only the student\'s assigned university supervisor can review this proposal.')
    if proposal.status != S.PENDING:
        raise ValidationError('This proposal was already reviewed.')
    if decision not in DECISION_STATUS:
        raise ValidationError('Choose a decision.')
    comments = (comments or '').strip()
    if decision in (ProposalReview.Decision.REJECTED, ProposalReview.Decision.REVISION) and not comments:
        raise ValidationError({'comments': 'Please explain the decision in a comment.'})
    review = ProposalReview.objects.create(proposal=proposal, reviewer=actor, decision=decision, comments=comments)
    proposal.status = DECISION_STATUS[decision]
    proposal.save(update_fields=['status'])
    titles = {S.APPROVED: 'Proposal approved', S.REJECTED: 'Proposal rejected', S.REVISION: 'Proposal needs revision'}
    message = f'Your proposal "{proposal.title}" is {proposal.get_status_display().lower()}.'
    if comments:
        message += f' Supervisor comment: {comments}'
    notify(proposal.student.user, Notification.EventType.PROPOSAL, titles[proposal.status], message,
           reverse('proposals:proposal_detail', args=[proposal.pk]))  # STU-SR9.1: dashboard + email
    return review
