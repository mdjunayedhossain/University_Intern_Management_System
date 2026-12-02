"""Small view helpers shared by all apps."""

from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme


def safe_redirect(request, default, *args, **kwargs):
    """Redirect to the posted ``next`` URL when it is local, otherwise to ``default``."""
    target = request.POST.get('next') or request.GET.get('next')
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return redirect(target)
    return redirect(default, *args, **kwargs)


def paginate(request, queryset, per_page=20):
    from django.core.paginator import Paginator
    return Paginator(queryset, per_page).get_page(request.GET.get('page'))
