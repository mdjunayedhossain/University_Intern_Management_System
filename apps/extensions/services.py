"""Three-party extension approval (STU-UR7, USV-UR6, ADM-UR5, BR4, Q10, Q11)."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.accounts.models import User
from apps.internships.models import Placement
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_many
from apps.profiles.access import company_of, is_assigned_university_supervisor
from apps.reports.services import record_audit

from .models import ExtensionDecision, ExtensionOpinion, ExtensionRequest

S = ExtensionRequest.Status


def _admins():
    return User.objects.filter(role=User.Role.ADMIN, is_active=True, approval_status=User.ApprovalStatus.APPROVED)


@transaction.atomic
def request_extension(*, actor, reason, new_end_date):
    placement = Placement.objects.select_for_update().select_related('student__user', 'internship__company')\
        .filter(student__user=actor, status__in=Placement.ONGOING).first()
    if placement is None:
        raise ValidationError('You need an ongoing internship to request an extension.')
    if placement.extension_requests.filter(status=S.PENDING).exists():
        raise ValidationError('You already have an extension request waiting for a decision.')
    req = ExtensionRequest(placement=placement, reason=reason.strip(), current_end_date=placement.end_date,
                           new_end_date=new_end_date)
    req.full_clean()
    req.save()
    link = reverse('extensions:extension_detail', args=[req.pk])
    recipients = []
    assignment = placement.student.supervisor_assignments.filter(is_active=True)\
        .select_related('university_supervisor__user', 'company_supervisor__user').first()
    if assignment:
        recipients.append(assignment.university_supervisor.user)
    recipients += [s.user for s in placement.internship.company.supervisors.select_related('user')]
    notify_many(recipients, Notification.EventType.EXTENSION, 'Extension request needs your opinion',
                f'{actor.get_full_name()} asks to extend the internship to {new_end_date:%d %b %Y}.', link)
    notify_many(_admins(), Notification.EventType.EXTENSION, 'New extension request',
                f'{actor.get_full_name()} asked for an extension. Sign-off is possible after both opinions.', link,
                send_email=False)
    return req


def opinion_role_for(actor, req):
    student = req.placement.student
    if actor.is_university_supervisor and is_assigned_university_supervisor(actor, student):
        return ExtensionOpinion.GivenByRole.UNIVERSITY
    if actor.is_company_supervisor:
        company = company_of(actor)
        if company and req.placement.internship.company_id == company.pk:
            return ExtensionOpinion.GivenByRole.COMPANY
    return None


@transaction.atomic
def give_opinion(*, actor, req, opinion, comments=''):
    """Recommend / do not recommend (USV-SR6.1). One opinion per role (BR4)."""
    req = ExtensionRequest.objects.select_for_update().select_related('placement__student__user').get(pk=req.pk)
    role = opinion_role_for(actor, req)
    if role is None:
        raise ValidationError('You cannot give an opinion on this request.')
    if req.status != S.PENDING:
        raise ValidationError('This request was already decided.')
    if opinion not in ExtensionOpinion.Opinion.values:
        raise ValidationError('Choose Recommend or Do not recommend.')
    try:
        with transaction.atomic():
            op = ExtensionOpinion.objects.create(request=req, given_by=actor, given_by_role=role, opinion=opinion,
                                                 comments=(comments or '').strip())
    except IntegrityError:
        raise ValidationError(f'The {ExtensionOpinion.GivenByRole(role).label.lower()} opinion was already given.')
    link = reverse('extensions:extension_detail', args=[req.pk])
    notify(req.placement.student.user, Notification.EventType.EXTENSION, 'Opinion on your extension request',
           f'{actor.get_full_name()} ({op.get_given_by_role_display()}): {op.get_opinion_display()}.', link,
           send_email=False)
    if req.opinions.count() == 2:
        notify_many(_admins(), Notification.EventType.EXTENSION, 'Extension ready for sign-off',
                    f'Both supervisors gave their opinion on {req.placement.student.user.get_full_name()}\'s request.',
                    link)
    return op


@transaction.atomic
def decide_extension(*, actor, req, decision, remarks='', request=None):
    """Admin final approval (ADM-SR5.2). Only after both opinions (Q10); approval moves the end date (Q11)."""
    if not actor.is_uims_admin:
        raise ValidationError('Only the university admin can sign off extensions.')
    req = ExtensionRequest.objects.select_for_update().select_related('placement__student__user').get(pk=req.pk)
    if req.status != S.PENDING:
        raise ValidationError('This request was already decided.')
    if req.opinions.count() < 2:  # BR4: both opinions required before the decision
        raise ValidationError('Both the university and the company supervisor must give their opinion first.')
    if decision not in ExtensionDecision.Decision.values:
        raise ValidationError('Choose Approve or Reject.')
    ExtensionDecision.objects.create(request=req, decided_by=actor, decision=decision, remarks=(remarks or '').strip())
    req.status = S.APPROVED if decision == ExtensionDecision.Decision.APPROVED else S.REJECTED
    req.save(update_fields=['status'])
    placement = Placement.objects.select_for_update().get(pk=req.placement_id)
    old_end = placement.end_date
    if req.status == S.APPROVED:
        placement.end_date = req.new_end_date
        placement.save(update_fields=['end_date'])
    record_audit(actor, 'EXTENSION_APPROVED' if req.status == S.APPROVED else 'EXTENSION_REJECTED', req,
                 old={'end_date': old_end}, new={'end_date': placement.end_date, 'remarks': remarks}, request=request)
    verdict = 'approved' if req.status == S.APPROVED else 'rejected'
    message = f'Your extension request was {verdict}.'
    if req.status == S.APPROVED:
        message += f' Your internship now ends on {placement.end_date:%d %b %Y}.'
    if remarks:
        message += f' Admin remark: {remarks}'
    notify(req.placement.student.user, Notification.EventType.EXTENSION, f'Extension {verdict}', message,
           reverse('extensions:extension_detail', args=[req.pk]))  # STU-SR9.2
    return req
