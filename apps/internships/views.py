"""Internship search/apply (student), posts/applicants/interns (company), placements (admin)."""

import json

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import ADMIN, COMPANY_SUPERVISOR, STUDENT, UNIVERSITY_SUPERVISOR, role_required
from apps.core import ai
from apps.core.forms import apply_model_validation
from apps.core.utils import paginate, safe_redirect
from apps.profiles.access import company_of

from . import selectors, services
from .forms import ApplicantFilterForm, InternshipForm, InternshipSearchForm, PlacementStatusForm
from .models import Application, Internship, Placement


# --- Student ------------------------------------------------------------------------------------------------------

@role_required(STUDENT)
def search(request):
    form = InternshipSearchForm(request.GET or None, choices=selectors.search_choices())
    filters = form.cleaned_data if form.is_valid() else {}
    qs = selectors.search_internships(**{k: v for k, v in filters.items() if v})
    page = paginate(request, qs)
    student = request.user.student_profile
    applied = set(student.applications.values_list('internship_id', flat=True))
    return render(request, 'internships/search.html', {
        'form': form, 'page_obj': page, 'internships': page.object_list, 'applied': applied,
        'has_filters': any(filters.values()) if filters else False,
    })


@role_required(STUDENT)
def recommended(request):
    """AI match recommendations with a score (STU-SR3.2, STU-FR6)."""
    student = request.user.student_profile
    applied = set(student.applications.values_list('internship_id', flat=True))
    scored = []
    for internship in selectors.open_internships().exclude(pk__in=applied)[:200]:
        details = ai.match_details(student, internship)
        if details['score'] > 0:
            scored.append({'internship': internship, **details})
    scored.sort(key=lambda r: -r['score'])
    return render(request, 'internships/recommended.html', {'results': scored[:10], 'student': student})


@role_required(STUDENT, UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR, ADMIN)
def internship_detail(request, pk):
    user = request.user
    if user.is_student:
        qs = Internship.objects.filter(Q(pk__in=selectors.open_internships().values('pk'))
                                       | Q(applications__student__user=user))
    elif user.is_company_supervisor:
        qs = selectors.internships_for_company(user)
    else:
        qs = Internship.objects.all()
    internship = get_object_or_404(qs.select_related('company', 'semester').distinct(), pk=pk)
    context = {'internship': internship}
    if user.is_student:
        student = user.student_profile
        context['application'] = student.applications.filter(internship=internship).first()
        context['block_reason'] = services.apply_block_reason(student, internship)
        context['match'] = ai.match_details(student, internship)
    return render(request, 'internships/internship_detail.html', context)


@role_required(STUDENT)
@require_POST
def apply(request, pk):
    internship = get_object_or_404(selectors.open_internships(), pk=pk)
    try:
        services.apply(actor=request.user, internship=internship)
        messages.success(request, f'You applied for {internship.title}. Track it under My Applications.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('internships:internship_detail', pk=pk)


@role_required(STUDENT)
def my_applications(request):
    applications = selectors.applications_for_student(request.user)
    return render(request, 'internships/my_applications.html', {'applications': applications})


@role_required(STUDENT)
@require_POST
def withdraw(request, pk):
    application = get_object_or_404(selectors.applications_for_student(request.user), pk=pk)
    try:
        services.withdraw_application(actor=request.user, application=application)
        messages.success(request, 'Your application was withdrawn.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('internships:my_applications')


# --- Company supervisor -------------------------------------------------------------------------------------------

@role_required(COMPANY_SUPERVISOR)
def company_posts(request):
    status = request.GET.get('status', '')
    posts = selectors.internships_for_company(request.user)
    if status in Internship.Status.values:
        posts = posts.filter(status=status)
    return render(request, 'internships/company_posts.html', {
        'posts': posts.order_by('-created_at'), 'status': status, 'statuses': Internship.Status.choices,
    })


@role_required(COMPANY_SUPERVISOR)
def post_form(request, pk=None):
    instance = get_object_or_404(selectors.internships_for_company(request.user), pk=pk) if pk else None
    form = InternshipForm(request.POST or None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        try:
            internship = services.save_internship(actor=request.user, internship=form.instance)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            if request.POST.get('publish') and internship.status == Internship.Status.DRAFT:
                services.change_internship_status(actor=request.user, internship=internship, status=Internship.Status.OPEN)
                messages.success(request, f'"{internship.title}" is published and open for applications.')
            else:
                messages.success(request, f'"{internship.title}" is saved.')
            return redirect('internships:company_posts')
    return render(request, 'internships/post_form.html', {
        'form': form, 'internship': instance, 'ai_enabled': ai.text_features_enabled(),
    })


@role_required(COMPANY_SUPERVISOR)
@require_POST
def post_status(request, pk, status):
    internship = get_object_or_404(selectors.internships_for_company(request.user), pk=pk)
    try:
        services.change_internship_status(actor=request.user, internship=internship, status=status.upper())
        messages.success(request, f'"{internship.title}" is now {Internship.Status(status.upper()).label.lower()}.')
    except (ValidationError, ValueError) as exc:
        messages.warning(request, ' '.join(getattr(exc, 'messages', ['Invalid status.'])))
    return safe_redirect(request, 'internships:company_posts')


@role_required(COMPANY_SUPERVISOR)
@require_POST
def api_draft_post(request):
    """AI draft for post description/requirements (CSV-SR1.4). Returns text; nothing is saved (NF5)."""
    try:
        payload = json.loads(request.body or '{}')
        ai.take_user_quota(request.user)
        data = ai.draft_internship_post(title=payload.get('title', ''), field=payload.get('field', ''),
                                        location=payload.get('location', ''),
                                        duration_weeks=payload.get('duration_weeks', ''),
                                        skills=payload.get('requirements', ''))
    except ai.AIUnavailable as exc:
        status = 429 if 'AI requests for this hour' in str(exc) else 503
        return JsonResponse({'ok': False, 'error': str(exc)}, status=status)
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Invalid request.'}, status=400)
    return JsonResponse({'ok': True, 'data': data})


@role_required(COMPANY_SUPERVISOR)
def company_applicants(request):
    company = company_of(request.user)
    form = ApplicantFilterForm(request.GET or None, company=company)
    qs = selectors.applicants_for_company(request.user)
    sort = 'match'
    status = ''
    if form.is_valid():
        c = form.cleaned_data
        status = c['status']
        sort = c['sort'] or 'match'
        if c['internship']:
            qs = qs.filter(internship=c['internship'])
        if c['department']:
            qs = qs.filter(student__department=c['department'])
        if c['cgpa_min'] is not None:
            qs = qs.filter(student__cgpa__gte=c['cgpa_min'])
        if c['cgpa_max'] is not None:
            qs = qs.filter(student__cgpa__lte=c['cgpa_max'])
        for skill in [s.strip() for s in (c['skills'] or '').split(',') if s.strip()]:
            qs = qs.filter(student__skills__icontains=skill)
        if c['projects']:
            qs = qs.filter(student__projects__icontains=c['projects'])
    if status == 'ALL':
        pass
    elif status:
        qs = qs.filter(status=status)
    else:
        qs = qs.filter(status__in=[Application.Status.APPLIED, Application.Status.SHORTLISTED])
    order = {'match': [F('match_score').desc(nulls_last=True), '-applied_at'],
             'cgpa': [F('student__cgpa').desc(nulls_last=True)], 'recent': ['-applied_at']}[sort]
    page = paginate(request, qs.order_by(*order))
    return render(request, 'internships/company_applicants.html', {
        'form': form, 'page_obj': page, 'applications': page.object_list, 'sort': sort,
    })


@role_required(COMPANY_SUPERVISOR)
def application_detail(request, pk):
    application = get_object_or_404(selectors.applicants_for_company(request.user), pk=pk)
    match = ai.match_details(application.student, application.internship)
    return render(request, 'internships/application_detail.html', {'application': application, 'match': match})


@role_required(COMPANY_SUPERVISOR)
@require_POST
def application_action(request, pk, action):
    application = get_object_or_404(selectors.applicants_for_company(request.user), pk=pk)
    try:
        result = services.decide_application(actor=request.user, application=application, action=action, request=request)
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    else:
        name = application.student.user.get_full_name()
        if isinstance(result, Placement):
            messages.success(request, f'{name} is selected. The placement was created and the student was notified.')
        else:
            messages.success(request, f'{name}: application {result.get_status_display().lower()}.')
    return safe_redirect(request, 'internships:application_detail', pk=pk)


@role_required(COMPANY_SUPERVISOR)
def company_interns(request):
    placements = selectors.placements_for_user(request.user).filter(status__in=Placement.ONGOING)\
        .prefetch_related('submissions__reviews')
    rows = []
    for p in placements:
        pending = [s for s in p.submissions.all() if not any(r.reviewer_id == request.user.pk for r in s.reviews.all())]
        rows.append({'placement': p, 'pending_reviews': len(pending),
                     'has_final': p.evaluations.filter(component__component='COMPANY_SUPERVISOR').exists()})
    return render(request, 'internships/company_interns.html', {'rows': rows})


@role_required(COMPANY_SUPERVISOR, ADMIN)
def history(request):
    """Closed posts and past interns, read-only (CSV-SR4.3, CSV-FR14)."""
    placements = selectors.placements_for_user(request.user).filter(
        status__in=[Placement.Status.COMPLETED, Placement.Status.TERMINATED]).select_related('final_grade', 'certificate')
    if request.user.is_company_supervisor:
        closed_posts = selectors.internships_for_company(request.user).filter(status=Internship.Status.CLOSED)
    else:
        closed_posts = Internship.objects.filter(status=Internship.Status.CLOSED).select_related('company')
    q = request.GET.get('q', '').strip()
    if q:
        placements = placements.filter(Q(student__user__first_name__icontains=q) | Q(student__user__last_name__icontains=q)
                                       | Q(internship__title__icontains=q) | Q(internship__company__name__icontains=q))
    page = paginate(request, placements.order_by('-end_date'))
    return render(request, 'internships/history.html', {'page_obj': page, 'placements': page.object_list,
                                                        'closed_posts': closed_posts[:20], 'q': q})


# --- Admin / university supervisor: placements --------------------------------------------------------------------

@role_required(ADMIN)
def placement_list(request):
    status = request.GET.get('status', '')
    qs = selectors.placements_for_user(request.user)
    if status in Placement.Status.values:
        qs = qs.filter(status=status)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(student__user__first_name__icontains=q) | Q(student__user__last_name__icontains=q)
                       | Q(student__student_id__icontains=q) | Q(internship__company__name__icontains=q))
    page = paginate(request, qs.order_by('-created_at'))
    return render(request, 'internships/placement_list.html', {
        'page_obj': page, 'placements': page.object_list, 'status': status, 'statuses': Placement.Status.choices,
        'q': q, 'status_form': PlacementStatusForm(),
    })


@role_required(ADMIN, UNIVERSITY_SUPERVISOR)
@require_POST
def placement_status(request, pk):
    placement = get_object_or_404(selectors.placements_for_user(request.user), pk=pk)
    form = PlacementStatusForm(request.POST)
    if not form.is_valid():
        raise Http404
    try:
        services.change_placement_status(actor=request.user, placement=placement, status=form.cleaned_data['status'],
                                         reason=form.cleaned_data['reason'], request=request)
        messages.success(request, f'Placement is now {Placement.Status(form.cleaned_data["status"]).label.lower()}.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return safe_redirect(request, 'internships:placement_list')
