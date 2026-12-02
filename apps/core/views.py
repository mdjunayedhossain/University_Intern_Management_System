"""Home, role dashboards, semesters, announcements and the public intern page."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import ADMIN, STUDENT, approved_required, role_required
from apps.profiles.models import Company

from . import dashboards, public_content, services
from .forms import ContactForm, DateInput, StyledFormMixin, apply_model_validation
from .models import Announcement, PublicInternStory, Semester


class SemesterForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Semester
        fields = ['term', 'year', 'start_date', 'end_date', 'late_rule', 'is_current']
        widgets = {'start_date': DateInput(attrs={'data-term-start': ''}), 'end_date': DateInput(attrs={'data-term-end': ''}),
                   'term': forms.Select(attrs={'data-term-select': ''}), 'year': forms.NumberInput(attrs={'data-term-year': ''})}
        labels = {'is_current': 'This is the current internship semester', 'late_rule': 'Late submissions (BR3)'}
        help_texts = {'start_date': 'Filled in from the term; change it if your calendar differs.'}

    col_classes = {'term': 'col-md-6', 'year': 'col-md-6', 'start_date': 'col-md-6', 'end_date': 'col-md-6'}


class AnnouncementForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ['title', 'body', 'audience', 'is_published']
        widgets = {'body': forms.Textarea(attrs={'rows': 6})}
        labels = {'is_published': 'Published (visible on dashboards)'}


class StoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = PublicInternStory
        fields = ['company', 'title', 'experience_text', 'is_visible']
        widgets = {'experience_text': forms.Textarea(attrs={'rows': 8})}
        labels = {'experience_text': 'Your experience', 'is_visible': 'Show this story on the public intern page'}
        help_texts = {'is_visible': 'You can hide it again at any time.'}

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        companies = Company.objects.filter(internships__placements__student=student).distinct()
        self.fields['company'].queryset = companies
        if not self.instance.pk and len(companies) == 1:
            self.fields['company'].initial = companies[0].pk


# --- Public -------------------------------------------------------------------------------------------------------

def home(request):
    if request.user.is_authenticated and request.user.is_approved:
        return redirect('core:dashboard')
    stats = {
        'companies': Company.objects.filter(access_status='APPROVED').count(),
        'open': Company.objects.filter(internships__status='OPEN', access_status='APPROVED').distinct().count(),
        'stories': PublicInternStory.objects.filter(is_visible=True, is_hidden_by_admin=False).count(),
    }
    return render(request, 'core/home.html', {'stats': stats, 'faqs': public_content.home_faqs(), 'show_art': True})


def about(request):
    return render(request, 'core/about.html', {'steps': public_content.STEPS})


def faq(request):
    return render(request, 'core/faq.html', {'groups': public_content.FAQ_GROUPS})


def privacy(request):
    return render(request, 'core/privacy.html')


def credits(request):
    return render(request, 'core/credits.html', {'photos': public_content.PHOTOS})


def terms(request):
    return render(request, 'core/terms.html')


CONTACT_COOLDOWN_SECONDS = 30


def contact(request):
    """Public contact form. Sends one email to the support address set by the admin; nothing is stored."""
    from django.core.mail import EmailMessage
    from django.conf import settings as dj_settings

    from .site import site_settings
    portal = site_settings()
    can_send = bool(portal.support_email)
    form = ContactForm(request.POST or None, initial=_contact_initial(request))
    if request.method == 'POST' and can_send and form.is_valid():
        now = timezone.now().timestamp()
        if now - request.session.get('contact_last', 0) < CONTACT_COOLDOWN_SECONDS:
            messages.warning(request, 'Please wait a moment before sending another message.')
        else:
            d = form.cleaned_data
            subject = ' '.join(f'[{portal.system_name} contact] {d["subject"]}'.split())
            body = f'From: {d["name"]} <{d["email"]}>' + chr(10) * 2 + d['message']
            mail = EmailMessage(
                subject=subject, body=body,
                from_email=dj_settings.DEFAULT_FROM_EMAIL, to=[portal.support_email], reply_to=[d['email']],
            )
            try:
                mail.send(fail_silently=False)
            except Exception:  # SMTP down or misconfigured: tell the visitor without exposing details
                messages.error(request, 'Your message could not be sent right now. Please email us directly instead.')
            else:
                request.session['contact_last'] = now
                messages.success(request, 'Thank you. Your message has been sent and we will reply by email.')
                return redirect('core:contact')
    return render(request, 'core/contact.html', {'form': form, 'can_send': can_send})


def _contact_initial(request):
    user = request.user
    if user.is_authenticated:
        return {'name': user.get_full_name() or user.username, 'email': user.email}
    return {}


def public_page(request):
    """Public intern page, no login (STU-SR8.1, Q15). Private fields only with opt-in (NF11)."""
    from .site import site_settings
    if not site_settings().public_page_enabled and not (request.user.is_authenticated and request.user.is_approved):
        raise Http404
    q = request.GET.get('q', '').strip()
    companies = Company.objects.filter(access_status='APPROVED').annotate(
        interns=Count('internships__placements', distinct=True),
        open_posts=Count('internships', filter=Q(internships__status='OPEN'), distinct=True),
    ).filter(Q(interns__gt=0) | Q(open_posts__gt=0))
    if q:
        companies = companies.filter(Q(name__icontains=q) | Q(industry__icontains=q))
    return render(request, 'core/public_page.html', {
        'companies': companies.order_by('-interns', 'name')[:30], 'stories': services.public_stories(q), 'q': q,
    })


# --- Dashboards (STU-SR1.3, USV-SR1.2–1.4, ADM-SR1.1) -------------------------------------------------------------

@approved_required
def dashboard(request):
    user = request.user
    profile_attr = {'STUDENT': 'student_profile', 'UNIVERSITY_SUPERVISOR': 'university_supervisor_profile',
                    'COMPANY_SUPERVISOR': 'company_supervisor_profile'}.get(user.role)
    if profile_attr and not hasattr(user, profile_attr):
        return render(request, 'core/profile_missing.html', status=409)
    if user.is_student:
        return render(request, 'core/dashboard_student.html', dashboards.student_dashboard(user))
    if user.is_university_supervisor:
        return render(request, 'core/dashboard_university.html', dashboards.university_supervisor_dashboard(user))
    if user.is_company_supervisor:
        return render(request, 'core/dashboard_company.html', dashboards.company_supervisor_dashboard(user))
    return render(request, 'core/dashboard_admin.html', dashboards.admin_dashboard(user))


# --- Semesters (ADM-SR4.1, ADM-FR7) -----------------------------------------------------------------------------

@role_required(ADMIN)
def semester_list(request):
    semesters = Semester.objects.prefetch_related('grading_components')
    return render(request, 'core/semester_list.html', {'semesters': semesters})


@role_required(ADMIN)
def semester_form(request, pk=None):
    semester = get_object_or_404(Semester, pk=pk) if pk else Semester()
    initial = None
    if not pk:  # suggest the term after the latest one, with its standard dates
        latest = Semester.objects.order_by('-start_date').first()
        term, year = (Semester.next_term(latest.term, latest.year) if latest
                      else Semester.term_for(timezone.localdate()))
        start, end = Semester.standard_dates(term, year)
        initial = {'term': term, 'year': year, 'start_date': start, 'end_date': end}
    form = SemesterForm(request.POST or None, instance=semester, initial=initial)
    if request.method == 'POST' and form.is_valid():
        try:
            services.save_semester(actor=request.user, semester=form.instance, request=request)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, f'Semester {form.instance} saved.')
            if not form.instance.grading_components.exists():
                return redirect('evaluations:grading_weights', semester_pk=form.instance.pk)
            return redirect('core:semester_list')
    return render(request, 'core/semester_form.html', {'form': form, 'semester': semester if pk else None})


@role_required(ADMIN)
@require_POST
def semester_make_current(request, pk):
    semester = get_object_or_404(Semester, pk=pk)
    semester.is_current = True
    try:
        services.save_semester(actor=request.user, semester=semester, request=request)
        messages.success(request, f'{semester} is now the current semester.')
    except ValidationError as exc:
        messages.warning(request, ' '.join(exc.messages))
    return redirect('core:semester_list')


# --- Announcements (ADM-SR1.2) ----------------------------------------------------------------------------------

@role_required(ADMIN)
def announcement_list(request):
    return render(request, 'core/announcement_list.html',
                  {'announcements': Announcement.objects.select_related('published_by')})


@role_required(ADMIN)
def announcement_form(request, pk=None):
    announcement = get_object_or_404(Announcement, pk=pk) if pk else Announcement()
    form = AnnouncementForm(request.POST or None, instance=announcement)
    if request.method == 'POST' and form.is_valid():
        services.save_announcement(actor=request.user, announcement=form.instance)
        messages.success(request, 'Announcement saved.')
        return redirect('core:announcement_list')
    return render(request, 'core/announcement_form.html', {'form': form, 'announcement': announcement if pk else None})


# --- Stories (STU-UR8) ------------------------------------------------------------------------------------------

@role_required(STUDENT)
def my_stories(request):
    student = request.user.student_profile
    return render(request, 'core/my_stories.html', {'stories': student.stories.select_related('company'),
                                                    'can_write': student.placements.exists()})


@role_required(STUDENT)
def story_form(request, pk=None):
    student = request.user.student_profile
    story = get_object_or_404(PublicInternStory, pk=pk, student=student) if pk else PublicInternStory(student=student)
    form = StoryForm(request.POST or None, instance=story, student=student)
    if request.method == 'POST' and form.is_valid():
        try:
            services.save_story(actor=request.user, story=form.instance)
        except ValidationError as exc:
            apply_model_validation(form, exc)
        else:
            messages.success(request, 'Story saved.' + (' It is visible on the public page.' if form.instance.is_visible else ''))
            return redirect('core:my_stories')
    return render(request, 'core/story_form.html', {'form': form, 'story': story if pk else None, 'student': student})


@role_required(ADMIN)
def story_moderation(request):
    stories = PublicInternStory.objects.select_related('student__user', 'company').order_by('-created_at')
    return render(request, 'core/story_moderation.html', {'stories': stories})


@role_required(ADMIN)
@require_POST
def story_hide(request, pk):
    story = get_object_or_404(PublicInternStory, pk=pk)
    hidden = request.POST.get('hidden') == '1'
    services.set_story_hidden(actor=request.user, story=story, hidden=hidden, request=request)
    messages.success(request, 'Story hidden from the public page.' if hidden else 'Story shown again.')
    return redirect('core:story_moderation')
