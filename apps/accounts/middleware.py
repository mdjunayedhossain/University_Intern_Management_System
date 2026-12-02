"""Ends sessions of users who lost access after logging in (suspended, deleted, company rejected)."""

from django.contrib import messages
from django.contrib.auth import SESSION_KEY, get_user_model, logout
from django.shortcuts import redirect

from .backends import login_block_reason


class ApprovalGateMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            reason = None if user.is_superuser else login_block_reason(user)
        elif SESSION_KEY in request.session:
            # The backend already refused this session's user (BR1); find out why and end the session.
            stale = get_user_model().objects.filter(pk=request.session[SESSION_KEY]).first()
            reason = login_block_reason(stale) if stale else 'Your session has ended. Please log in again.'
            reason = reason or 'Your session has ended. Please log in again.'
        else:
            reason = None
        if reason:
            logout(request)
            messages.warning(request, reason)
            return redirect('accounts:login')
        return self.get_response(request)
