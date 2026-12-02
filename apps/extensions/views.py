"""Extension request (student), opinions (supervisors), sign-off (admin)."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import ADMIN, COMPANY_SUPERVISOR, STUDENT, UNIVERSITY_SUPERVISOR, role_required
from apps.core.forms import DateInput, StyledFormMixin, apply_model_validation
from apps.core.utils import paginate
from apps.internships.models import Placement
from apps.internships.selectors import placements_for_user

from . import services
from .models import ExtensionOpinion, ExtensionRequest


class ExtensionRequestForm(StyledFormMixin, forms.Form):
    new_end_date = forms.DateField(widget=DateInput(), label='New end date')
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 5}), label='Reason')


def requests_for_user(user):
    qs = ExtensionRequest.objects.select_related('placement__student__user', 'placement__internship__company', 'decision')\
        .prefetch_related('opinions__given_by')
    if user.is_uims_admin:
        return qs
    return qs.filter(placement__in=placements_for_user(user))


def tracker(req):
    """Three steps for the status tracker (STU-SR7.2)."""
    ops = {o.given_by_role: o for o in req.opinions.all()}
    steps = []
    for role, label in ExtensionOpinion.GivenByRole.choices:
        op = ops.get(role)
        state = 'pending' if op is None else ('done' if op.opinion == 'RECOMMEND' else 'negative')
        steps.append({'label': f'{label} opinion', 'state': state, 'text': op.get_opinion_display() if op else 'Waiting',
                      'comment': op.comments if op else '', 'by': op.given_by.get_full_name() if op else ''})
    decision = getattr(req, 'decision', None)
    steps.append({'label': 'Admin decision', 'state': 'pending' if decision is None else (
        'done' if decision.decision == 'APPROVED' else 'negative'),
        'text': ('Approved' if decision.decision == 'APPROVED' else 'Rejected') if decision else 'Waiting',
        'comment': decision.remarks if decision else '', 'by': decision.decided_by.get_full_name() if decision else ''})
    current = next((i for i, s in enumerate(steps) if s['state'] == 'pending'), None)
    if current is not None:
        steps[current]['state'] = 'current'
    return steps


@role_required(STUDENT)
def my_extensions(request):
    placement = placements_for_user(request.user).filter(status__in=Placement.ONGOING).first()
    items = [{'req': r, 'steps': tracker(r)} for r in requests_for_user(request.user)]
    can_request = placement is not None and not any(i['req'].status == 'PENDING' for i in items)
    return render(request, 'extensions/my_extensions.html', {'items': items, 'placement': placement,
                                                              'can_request': can_request})


@role_required(STUDENT)
def extension_create(request):
    placement = placements_for_user(request.user).filter(status__in=Placement.ONGOING).first()
    form = ExtensionRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            req = services.request_extension(actor=request.user, reason=form.cleaned_data['reason'],
                                             new_end_date=form.cleaned_data['new_end_date'])
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Extension request sent to both supervisors and the admin.')
            return redirect('extensions:extension_detail', pk=req.pk)
    return render(request, 'extensions/extension_form.html', {'form': form, 'placement': placement})


@role_required(STUDENT, UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR, ADMIN)
def extension_detail(request, pk):
    req = get_object_or_404(requests_for_user(request.user), pk=pk)
    role = services.opinion_role_for(request.user, req) if not request.user.is_student else None
    already = role and req.opinions.filter(given_by_role=role).exists()
    return render(request, 'extensions/extension_detail.html', {
        'req': req, 'steps': tracker(req), 'can_opine': bool(role) and not already and req.status == 'PENDING',
        'can_decide': request.user.is_uims_admin and req.status == 'PENDING',
        'both_opinions': req.opinions.count() >= 2,
    })


@role_required(UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)
def supervisor_list(request):
    items = []
    for req in requests_for_user(request.user):
        role = services.opinion_role_for(request.user, req)
        mine = next((o for o in req.opinions.all() if o.given_by_role == role), None)
        items.append({'req': req, 'mine': mine, 'needs_me': req.status == 'PENDING' and mine is None})
    items.sort(key=lambda i: (not i['needs_me'], -i['req'].requested_at.timestamp()))
    return render(request, 'extensions/supervisor_list.html', {'items': items})


@role_required(UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)
@require_POST
def give_opinion(request, pk):
    req = get_object_or_404(requests_for_user(request.user), pk=pk)
    try:
        services.give_opinion(actor=request.user, req=req, opinion=request.POST.get('opinion', ''),
                              comments=request.POST.get('comments', '')[:2000])
        messages.success(request, 'Your opinion was sent to the admin.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('extensions:extension_detail', pk=pk)


@role_required(ADMIN)
def admin_list(request):
    status = request.GET.get('status', 'PENDING')
    qs = requests_for_user(request.user)
    if status in ExtensionRequest.Status.values:
        qs = qs.filter(status=status)
    page = paginate(request, qs)
    items = [{'req': r, 'opinions': len(r.opinions.all())} for r in page.object_list]
    return render(request, 'extensions/admin_list.html', {'items': items, 'page_obj': page, 'status': status,
                                                          'statuses': ExtensionRequest.Status.choices})


@role_required(ADMIN)
@require_POST
def decide(request, pk):
    req = get_object_or_404(requests_for_user(request.user), pk=pk)
    try:
        services.decide_extension(actor=request.user, req=req, decision=request.POST.get('decision', ''),
                                  remarks=request.POST.get('remarks', '')[:2000], request=request)
        messages.success(request, 'Decision saved and the student was notified.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('extensions:extension_detail', pk=pk)
