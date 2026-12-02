"""Proposal submit/status (student), queue/review (university supervisor)."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import ADMIN, STUDENT, UNIVERSITY_SUPERVISOR, role_required
from apps.core.forms import StyledFormMixin, apply_model_validation

from . import services
from .models import ProjectProposal, ProposalReview


class ProposalForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ProjectProposal
        fields = ['title', 'description', 'file']
        widgets = {'description': forms.Textarea(attrs={'rows': 8})}
        labels = {'file': 'Proposal file (optional)'}


class ReviewForm(StyledFormMixin, forms.Form):
    decision = forms.ChoiceField(choices=ProposalReview.Decision.choices, widget=forms.HiddenInput)
    comments = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}),
                               help_text='Required when you reject or request a revision.')


def proposals_for_user(user):
    qs = ProjectProposal.objects.select_related('student__user', 'student__department')
    if user.is_uims_admin:
        return qs
    if user.is_student:
        return qs.filter(student__user=user)
    if user.is_university_supervisor:
        from apps.profiles.access import university_supervisor_students_q
        return qs.filter(university_supervisor_students_q(user, prefix='student__')).distinct()
    return qs.none()


@role_required(STUDENT)
def my_proposals(request):
    student = request.user.student_profile
    proposals = student.proposals.prefetch_related('reviews__reviewer')
    return render(request, 'proposals/my_proposals.html', {
        'proposals': proposals, 'latest': proposals.first(), 'block_reason': services.submit_block_reason(student),
        'supervisor': services.active_supervisor(student),
    })


@role_required(STUDENT)
def proposal_create(request, previous_pk=None):
    previous = get_object_or_404(proposals_for_user(request.user), pk=previous_pk) if previous_pk else None
    initial = {'title': previous.title, 'description': previous.description} if previous else None
    form = ProposalForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            proposal = services.submit_proposal(actor=request.user, title=form.cleaned_data['title'],
                                                description=form.cleaned_data['description'],
                                                file=form.cleaned_data.get('file'), previous=previous)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Proposal submitted. Your supervisor has been notified.')
            return redirect('proposals:proposal_detail', pk=proposal.pk)
    if previous is None and request.method == 'GET':
        reason = services.submit_block_reason(request.user.student_profile)
        if reason:
            messages.warning(request, reason)
            return redirect('proposals:my_proposals')
    return render(request, 'proposals/proposal_form.html', {'form': form, 'previous': previous})


@role_required(STUDENT, UNIVERSITY_SUPERVISOR, ADMIN)
def proposal_detail(request, pk):
    proposal = get_object_or_404(proposals_for_user(request.user).prefetch_related('reviews__reviewer'), pk=pk)
    versions = []
    node = proposal
    while node is not None:
        versions.append(node)
        node = node.previous_version
    newer = getattr(proposal, 'next_version', None)
    return render(request, 'proposals/proposal_detail.html', {
        'proposal': proposal, 'versions': versions, 'newer': newer, 'review_form': ReviewForm(),
        'can_review': request.user.is_university_supervisor and proposal.status == ProjectProposal.Status.PENDING,
    })


@role_required(UNIVERSITY_SUPERVISOR)
def queue(request):
    status = request.GET.get('status', 'PENDING')
    qs = proposals_for_user(request.user)
    if status in ProjectProposal.Status.values:
        qs = qs.filter(status=status)
    return render(request, 'proposals/queue.html', {
        'proposals': qs.order_by('submitted_at' if status == 'PENDING' else '-submitted_at'),
        'status': status, 'statuses': ProjectProposal.Status.choices,
    })


@role_required(UNIVERSITY_SUPERVISOR)
@require_POST
def review(request, pk):
    proposal = get_object_or_404(proposals_for_user(request.user), pk=pk)
    form = ReviewForm(request.POST)
    if form.is_valid():
        try:
            services.review_proposal(actor=request.user, proposal=proposal, decision=form.cleaned_data['decision'],
                                     comments=form.cleaned_data['comments'])
            messages.success(request, 'Decision saved. The student was notified by dashboard and email.')
        except ValidationError as exc:
            messages.warning(request, ' '.join(exc.messages))
    else:
        messages.warning(request, 'Choose a decision.')
    return redirect('proposals:proposal_detail', pk=pk)
