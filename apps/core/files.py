"""
Protected file downloads (NF3, D-008). Uploaded files are never served from MEDIA_URL.

Each ``kind`` maps to a model, its file field and a function returning the owning student.
"""

import mimetypes
import os

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404

from apps.profiles.access import can_view_student

FILE_KINDS = {
    # kind: (model label, file field, path from the record to its StudentProfile, applicants may see)
    'cv': ('profiles.StudentProfile', 'cv_file', '', True),
    'proposal': ('proposals.ProjectProposal', 'file', 'student', False),
    'submission': ('tasks.TaskSubmission', 'file', 'placement.student', False),
    'final-report': ('evaluations.FinalReport', 'report_file', 'placement.student', False),
    'presentation': ('evaluations.FinalReport', 'presentation_file', 'placement.student', False),
    'certificate': ('evaluations.Certificate', 'pdf_file', 'placement.student', False),
}


def _resolve(obj, path):
    for attr in filter(None, path.split('.')):
        obj = getattr(obj, attr)
    return obj


def user_can_download(user, kind, obj):
    if kind == 'avatar':  # profile pictures are visible to every approved, logged-in user
        return user.is_authenticated and user.is_approved
    if kind == 'report':
        return user.is_authenticated and user.is_approved and user.is_uims_admin
    _label, _field, student_path, applicants = FILE_KINDS[kind]
    return can_view_student(user, _resolve(obj, student_path), include_applicants=applicants)


@login_required
def file_download(request, kind, pk):
    """Stream an uploaded file after checking that the user may see it; otherwise 404."""
    if kind == 'report':
        label, field = 'reports.Report', 'file'
    elif kind == 'avatar':
        label, field = 'accounts.User', 'avatar'
    elif kind in FILE_KINDS:
        label, field = FILE_KINDS[kind][:2]
    else:
        raise Http404
    obj = apps.get_model(label).objects.filter(pk=pk).first()
    if obj is None or not user_can_download(request.user, kind, obj):
        raise Http404
    file_field = getattr(obj, field)
    if not file_field or not os.path.exists(file_field.path):
        raise Http404
    filename = os.path.basename(file_field.name)
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    if content_type.startswith('image/'):
        response = FileResponse(open(file_field.path, 'rb'), content_type=content_type)
        response['Cache-Control'] = 'private, max-age=3600'
        return response
    as_attachment = request.GET.get('inline') != '1' or content_type != 'application/pdf'
    return FileResponse(open(file_field.path, 'rb'), as_attachment=as_attachment, filename=filename,
                        content_type=content_type)


def file_url(kind, obj):
    """URL of the protected download for ``obj`` (used by templates)."""
    from django.urls import reverse
    return reverse('core:file_download', args=[kind, obj.pk])
