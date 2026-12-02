"""Role-based access helpers (NF6). Every non-public view uses one of these."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from .models import User

STUDENT = User.Role.STUDENT
UNIVERSITY_SUPERVISOR = User.Role.UNIVERSITY_SUPERVISOR
COMPANY_SUPERVISOR = User.Role.COMPANY_SUPERVISOR
ADMIN = User.Role.ADMIN
SUPERVISORS = (UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR)


def has_role(user, *roles):
    """True when the user is logged in, approved and has one of ``roles``."""
    return bool(user and user.is_authenticated and user.is_approved and user.role in roles)


def role_required(*roles):
    """Function-view decorator: login required, then 403 unless the user has one of ``roles``."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not has_role(request.user, *roles):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


def approved_required(view_func):
    """Function-view decorator: any approved role (BR1)."""
    return role_required(STUDENT, UNIVERSITY_SUPERVISOR, COMPANY_SUPERVISOR, ADMIN)(view_func)


class ApprovedUserRequiredMixin(LoginRequiredMixin):
    """Login required and the account must be approved (BR1)."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_approved:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class RoleRequiredMixin(ApprovedUserRequiredMixin):
    """Class-view mixin: set ``allowed_roles`` to the roles that may open the view."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not has_role(request.user, *self.allowed_roles):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
