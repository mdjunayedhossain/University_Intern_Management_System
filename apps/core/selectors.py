"""
Read-only helpers shared by dashboards and overview pages: Internship Journey Rail (DESIGN.md §11.5)
and student progress (USV-SR1.3, USV-SR4.3). Uses reverse relations only, no feature-app imports.
"""

from django.utils import timezone

ONGOING = ('ACTIVE', 'ON_HOLD')


def current_placement(student):
    """The ongoing placement, otherwise the most recent one, otherwise None."""
    placements = student.placements.select_related('internship__company', 'internship__semester')
    return placements.filter(status__in=ONGOING).first() or placements.first()


def placement_progress(placement):
    """Reviewed task share and elapsed days for one placement."""
    if placement is None:
        return {'tasks_total': 0, 'tasks_reviewed': 0, 'task_percent': 0, 'days_elapsed': 0, 'days_total': 0,
                'time_percent': 0, 'submissions': 0}
    tasks = placement.tasks.all()
    tasks_total = tasks.count()
    tasks_reviewed = tasks.filter(submissions__reviews__isnull=False).distinct().count()
    days_total = max((placement.end_date - placement.start_date).days, 1)
    today = timezone.localdate()
    days_elapsed = min(max((today - placement.start_date).days, 0), days_total)
    return {
        'tasks_total': tasks_total,
        'tasks_reviewed': tasks_reviewed,
        'task_percent': round(tasks_reviewed * 100 / tasks_total) if tasks_total else 0,
        'days_elapsed': days_elapsed,
        'days_total': days_total,
        'time_percent': round(days_elapsed * 100 / days_total),
        'submissions': placement.submissions.count(),
    }


def journey_for_student(student):
    """Stages: Approved → Applied → Placed → Proposal approved → Tasks (n/m) → Evaluated → Certified."""
    user = student.user
    first_application = student.applications.order_by('applied_at').first()
    placement = current_placement(student)
    approved_proposal = student.proposals.filter(status='APPROVED').order_by('-submitted_at').first()
    progress = placement_progress(placement)
    final_grade = getattr(placement, 'final_grade', None) if placement else None
    certificate = getattr(placement, 'certificate', None) if placement else None
    proposal_date = None
    if approved_proposal:
        review = approved_proposal.reviews.filter(decision='APPROVED').first()
        proposal_date = review.reviewed_at if review else approved_proposal.submitted_at

    n, m = progress['tasks_reviewed'], progress['tasks_total']
    stages = [
        ('Account approved', user.is_approved, user.approved_at),
        ('Applied', first_application is not None, getattr(first_application, 'applied_at', None)),
        ('Placed', placement is not None, getattr(placement, 'start_date', None)),
        ('Proposal approved', approved_proposal is not None, proposal_date),
        (f'Tasks ({n}/{m})', m > 0 and n >= m, None),
        ('Evaluated', final_grade is not None, getattr(final_grade, 'computed_at', None)),
        ('Certified', certificate is not None, getattr(certificate, 'issued_at', None)),
    ]
    current_index = next((i for i, (_, done, _) in enumerate(stages) if not done), len(stages) - 1)
    all_done = all(done for _, done, _ in stages)
    rows = []
    for i, (label, done, date) in enumerate(stages):
        if done and (i < current_index or all_done):
            state = 'done'
        elif i == current_index and not all_done:
            state = 'current'
        else:
            state = 'done' if done else 'upcoming'
        rows.append({'label': label, 'state': state, 'date': date})
    fill = 100 if all_done else round(current_index * 100 / (len(stages) - 1))
    on_hold = bool(placement and placement.status == 'ON_HOLD')
    current_label = stages[current_index][0]
    if all_done:
        summary = 'Internship completed and certified.'
    else:
        summary = f'Next step: {current_label.lower()}.'
    return {'stages': rows, 'current_index': current_index, 'current_label': current_label, 'fill': fill,
            'on_hold': on_hold, 'summary': summary, 'placement': placement, 'progress': progress}
