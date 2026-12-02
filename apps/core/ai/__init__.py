"""
UIMS AI adapter (ARCHITECTURE.md §8.3, D-007). Features call only these functions.

Matching and allocation always run locally (explainable keyword matching, rule-based allocation), so CVs never
leave the server (NF3). Text features (drafts, summaries) use the configured provider:
``groq`` (remote, needs AI_API_KEY; falls back to local text if it fails), ``local`` (template drafting and
extractive summaries, standard library only) or ``none`` (text features hidden).
Inputs are limited to skills, projects, CV text, department and internship/task text (NF2).
All output is a suggestion that a human must confirm (NF5) and is labelled in the UI (NF4).
"""

import logging
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

from . import providers
from .text import cv_text, sentences, terms, tokens

logger = logging.getLogger(__name__)
LOCAL_MODEL_NAME = 'uims-local-1'


class AIUnavailable(Exception):
    """Raised when a text feature is disabled or fails; callers show 'AI suggestion unavailable'."""


def text_features_enabled():
    """Provider configured in .env and AI text switched on by the admin (Settings)."""
    from apps.core.site import site_settings
    return settings.AI_PROVIDER != 'none' and site_settings().ai_text_enabled


def take_user_quota(user):
    """
    Count one AI text request for ``user``. Raises AIUnavailable when the hourly cap
    (AI_USER_HOURLY_LIMIT, 0 = unlimited) is used up, so one person cannot spend the shared
    provider budget (Groq: 1,000 requests/day, 8,000 tokens/minute on the current key).
    """
    from django.core.cache import cache
    from django.utils import timezone

    from apps.core.site import site_settings
    limit = site_settings().ai_user_hourly_limit
    if not limit:
        return
    key = f'ai-quota:{user.pk}:{timezone.now():%Y%m%d%H}'
    cache.add(key, 0, timeout=3600)
    used = cache.incr(key)
    if used > limit:
        raise AIUnavailable(f'You have used your {limit} AI requests for this hour. Please try again later.')


def current_model_name():
    return providers.model_name() if providers.remote_enabled() else LOCAL_MODEL_NAME


def _remote(prompt, max_tokens=500):
    """Remote text when a provider is configured; None means 'use the local result' (graceful fallback, NF1)."""
    if not providers.remote_enabled():
        return None
    try:
        return providers.chat(prompt, max_tokens=max_tokens)
    except providers.ProviderError:
        return None


# --- Matching (STU-SR3.2, STU-FR6, CSV-SR2.2, CSV-FR5) ---------------------------------------------------------------

def student_terms(student, include_cv=True):
    """Allowed profile inputs only: skills, projects, CV text, department name (NF2)."""
    bag = terms(student.skills) | terms(student.projects)
    if student.department_id:
        bag |= terms(student.department.name)
    if include_cv:
        bag |= terms(cv_text(student.cv_file))
    return bag


def internship_terms(internship):
    required = terms(internship.requirements)
    context = terms(f'{internship.title} {internship.field} {internship.description}')
    return required, context


def match_details(student, internship, include_cv=True):
    """Score 0–100 with the matched and missing requirement terms (explainable)."""
    have = student_terms(student, include_cv=include_cv)
    required, context = internship_terms(internship)
    if not required and not context:
        return {'score': Decimal('0.00'), 'matched': [], 'missing': []}
    matched_required = sorted(required & have)
    coverage = len(matched_required) / len(required) if required else 0
    context_overlap = len(context & have) / max(min(len(context), 12), 1)
    score = 100 * (0.75 * coverage + 0.25 * min(context_overlap, 1))
    score = Decimal(str(score)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return {'score': min(score, Decimal('100.00')), 'matched': readable_terms(matched_required)[:12],
            'missing': readable_terms(required - have)[:12]}


def readable_terms(found):
    """For display: 'power bi' instead of 'bi, power, power bi' (single words inside a listed phrase are dropped)."""
    found = set(found)
    inside = {word for phrase in found if ' ' in phrase for word in phrase.split()}
    return sorted(t for t in found if ' ' in t or t not in inside)


def match_score(student, internship):
    try:
        return match_details(student, internship)['score']
    except Exception:  # never break the page because of matching
        logger.exception('match_score failed')
        return Decimal('0.00')


# --- Allocation (ADM-FR6) --------------------------------------------------------------------------------------------

def suggest_allocation(student, limit=5):
    """Rank university supervisors by department, workload and free places (rules, not personal data)."""
    from django.db.models import Count, Q

    from apps.profiles.models import UniversitySupervisorProfile

    supervisors = UniversitySupervisorProfile.objects.filter(
        user__is_active=True, user__approval_status='APPROVED',
    ).select_related('user', 'department').annotate(active=Count('assignments', filter=Q(assignments__is_active=True)))
    ranked = []
    for sup in supervisors:
        free = sup.max_students - sup.active
        if free <= 0:
            continue
        same_dept = sup.department_id == student.department_id
        load = sup.active / sup.max_students
        score = (60 if same_dept else 0) + round((1 - load) * 40)
        reasons = []
        reasons.append('Same department' if same_dept else 'Different department')
        reasons.append(f'{sup.active}/{sup.max_students} students ({free} place{"s" if free != 1 else ""} free)')
        ranked.append({'supervisor': sup, 'score': score, 'reasons': reasons})
    ranked.sort(key=lambda r: (-r['score'], r['supervisor'].active, r['supervisor'].user.get_full_name()))
    return ranked[:limit]


# --- Drafting (CSV-SR1.4, CSV-FR3, CSV-FR9) ---------------------------------------------------------------------------

def draft_internship_post(*, title, field='', location='', duration_weeks='', skills=''):
    if not text_features_enabled():
        raise AIUnavailable('AI drafting is turned off.')
    title = (title or '').strip()
    if not title:
        raise AIUnavailable('Enter a title first so the draft has something to work with.')
    skill_list = [s.strip() for s in re.split(r'[,\n;]', skills or '') if s.strip()] or tokens(f'{title} {field}')[:4]
    field_text = field.strip() or 'the team'
    where = f' in {location.strip()}' if location and location.strip() else ''
    weeks = f' for {duration_weeks} weeks' if str(duration_weeks).strip() else ''
    description = (
        f'We are looking for a motivated {title} to join our {field_text} team{where}{weeks}. '
        f'You will work on real tasks with a mentor, take part in team meetings and deliver a small project by the '
        f'end of the internship. This is a good fit for students who want hands-on experience in {field_text.lower()}.'
    )
    requirements = '\n'.join([
        f'- Working knowledge of {", ".join(skill_list[:5])}',
        '- Willingness to learn and to ask questions',
        '- Good written and spoken communication',
        '- Able to commit to the full internship period',
    ])
    remote = _remote(
        f'Write an internship post. Title: {title}. Field: {field_text}. Location: {location or "not given"}. '
        f'Duration: {duration_weeks or "not given"} weeks. Skills wanted: {", ".join(skill_list[:8])}.\n'
        'Reply in exactly this format:\nDESCRIPTION:\n<2 short paragraphs>\nREQUIREMENTS:\n'
        '<4-6 lines starting with "- ">', max_tokens=600)
    if remote and 'REQUIREMENTS:' in remote:
        desc_part, req_part = remote.split('REQUIREMENTS:', 1)
        desc_part = desc_part.replace('DESCRIPTION:', '').strip()
        if desc_part and req_part.strip():
            return {'description': desc_part, 'requirements': req_part.strip()}
    return {'description': description, 'requirements': requirements}


RATING_OPENERS = {
    'GOOD': 'Good work on this submission.',
    'SATISFACTORY': 'This submission covers the main points.',
    'BAD': 'This submission needs more work.',
    '': 'Thank you for the submission.',
}


def draft_review_comment(*, submission_text, rating=''):
    if not text_features_enabled():
        raise AIUnavailable('AI drafting is turned off.')
    key_points = [t for t, _ in Counter(tokens(submission_text)).most_common(3)]
    focus = f' The work on {", ".join(key_points)} is clear.' if key_points and rating == 'GOOD' else (
        f' Please expand on {", ".join(key_points)} with more detail and examples.' if key_points else '')
    closing = {'GOOD': ' Keep up this standard in the next tasks.',
               'SATISFACTORY': ' Next time, add the steps you followed and what you learned.',
               'BAD': ' Please revise it and discuss any blockers with your supervisor.'}.get(rating, '')
    local = f'{RATING_OPENERS.get(rating, RATING_OPENERS[""])}{focus}{closing}'.strip()
    remote = _remote(
        "Draft a short, constructive review comment (3-4 sentences) from a supervisor on an intern's daily work. "
        'Write it to the intern directly, addressing them as "you" (never "the intern" or by name). '
        'Plain sentences only: no greeting, no sign-off, no headings, no lists. '
        f'Rating chosen: {rating or "none"}. Work description:\n{(submission_text or "")[:3000]}',
        max_tokens=250)
    return {'comments': remote or local}


# --- Summaries (USV-SR3.3, USV-FR6, ADM-SR6.4, ADM-FR11) ----------------------------------------------------------------

def summarize_text(text, max_sentences=3):
    """Extractive summary: the sentences with the most frequent key terms."""
    parts = sentences(text)
    if len(parts) <= max_sentences:
        return ' '.join(parts)
    freq = Counter(tokens(text))
    scored = sorted(enumerate(parts), key=lambda p: -sum(freq[t] for t in tokens(p[1])) / (len(tokens(p[1])) or 1))
    keep = sorted(i for i, _ in scored[:max_sentences])
    return ' '.join(parts[i] for i in keep)


def summarize_submissions(submissions):
    """Short summary of a student's submissions over a period (Q29)."""
    if not text_features_enabled():
        raise AIUnavailable('AI summaries are turned off.')
    items = list(submissions)
    if not items:
        raise AIUnavailable('There are no submissions to summarise in this period.')
    late = sum(1 for s in items if s.is_late)
    reviewed = sum(1 for s in items if s.reviews.exists())
    all_text = ' '.join(s.description for s in items)
    topics = ', '.join(t for t, _ in Counter(tokens(all_text)).most_common(5))
    facts = f'{len(items)} submission{"s" if len(items) != 1 else ""} in this period; {late} late; {reviewed} reviewed.'
    remote = _remote(
        'Summarise these internship task submissions for the supervisor in 3-5 short sentences: what was done, '
        f'progress, and anything that needs attention. Facts: {facts}\nSubmissions:\n'
        + '\n'.join(f'- {s.submitted_at:%d %b}: {s.description[:600]}' for s in items[:30]), max_tokens=350)
    if remote:
        return f'{facts}\n{remote}'
    lines = [
        facts,
        f'Main topics: {topics}.' if topics else '',
        f'Highlights: {summarize_text(all_text, 2)}' if all_text.strip() else '',
    ]
    return '\n'.join(line for line in lines if line)


def summarize_report(title, rows, headers):
    """Text summary + simple trends for an admin report (ADM-SR6.4)."""
    if not text_features_enabled():
        raise AIUnavailable('AI summaries are turned off.')
    if not rows:
        return f'{title}: no records match the selected filters.'
    lines = [f'{title}: {len(rows)} record{"s" if len(rows) != 1 else ""}.']
    numeric_cols = [i for i, _ in enumerate(headers) if all(_is_number(r[i]) for r in rows if r[i] not in ('', None))]
    for i in numeric_cols[:3]:
        values = [Decimal(str(r[i])) for r in rows if r[i] not in ('', None)]
        if values:
            avg = sum(values) / len(values)
            lines.append(f'{headers[i]}: average {avg:.1f}, highest {max(values)}, lowest {min(values)}.')
    text_cols = [i for i in range(len(headers)) if i not in numeric_cols]
    for i in text_cols[1:3]:
        counts = Counter(str(r[i]) for r in rows if r[i])
        if counts and len(counts) < len(rows):
            top, n = counts.most_common(1)[0]
            lines.append(f'Most common {headers[i].lower()}: {top} ({n} of {len(rows)}).')
    local = '\n'.join(lines)
    remote = _remote('Write a short summary (4-6 sentences) of this university internship report and highlight '
                     f'trends. Use only these computed facts:\n{local}', max_tokens=350)
    return remote or local


def _is_number(value):
    try:
        Decimal(str(value))
        return True
    except Exception:
        return False
