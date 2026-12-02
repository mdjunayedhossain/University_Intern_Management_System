"""Alerts page, mark read, click-through and unread-count JSON (STU-SR9.3)."""

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.permissions import approved_required as _approved
from apps.core.utils import paginate, safe_redirect

from . import services
from .models import Notification


@_approved
def notification_list(request):
    qs = Notification.objects.filter(recipient=request.user)
    state = request.GET.get('state', '')
    event_type = request.GET.get('type', '')
    if state == 'unread':
        qs = qs.filter(is_read=False)
    elif state == 'read':
        qs = qs.filter(is_read=True)
    if event_type in Notification.EventType.values:
        qs = qs.filter(event_type=event_type)
    page = paginate(request, qs)
    return render(request, 'notifications/notification_list.html', {
        'page_obj': page, 'items': page.object_list, 'state': state, 'event_type': event_type,
        'types': Notification.EventType.choices,
    })


@_approved
def notification_open(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notification.mark_read()
    link = notification.link
    if link and url_has_allowed_host_and_scheme(link, allowed_hosts={request.get_host()}):
        return redirect(link)
    return redirect('notifications:list')


@_approved
@require_POST
def notification_mark_read(request, pk):
    get_object_or_404(Notification, pk=pk, recipient=request.user).mark_read()
    return safe_redirect(request, 'notifications:list')


@_approved
@require_POST
def notification_mark_all(request):
    count = services.mark_all_read(user=request.user)
    messages.success(request, f'{count} notification{"s" if count != 1 else ""} marked as read.')
    return redirect('notifications:list')


@_approved
def api_unread_count(request):
    count = Notification.objects.filter(recipient=request.user, is_read=False).count()
    return JsonResponse({'ok': True, 'data': {'unread': count}})
