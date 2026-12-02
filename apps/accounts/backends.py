"""Authentication backend with the BR1 approval gate."""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


def login_block_reason(user):
    """
    Return a message explaining why ``user`` may not use UIMS, or ``None`` when access is allowed.

    BR1: accounts (and company access for company supervisors) work only after admin approval.
    """
    User = get_user_model()
    if not user.is_active:
        return 'This account has been deactivated. Please contact the university admin.'
    status = user.approval_status
    if status == User.ApprovalStatus.PENDING:
        return 'Your account is waiting for admin approval. You can log in once it is approved.'
    if status == User.ApprovalStatus.REJECTED:
        return 'Your registration was rejected by the university admin.'
    if status == User.ApprovalStatus.SUSPENDED:
        return 'Your account is suspended. Please contact the university admin.'
    if user.role == User.Role.COMPANY_SUPERVISOR:
        profile = getattr(user, 'company_supervisor_profile', None)
        if profile is None:
            return 'Your company supervisor profile is missing. Please contact the university admin.'
        access = profile.company.access_status
        if access == 'PENDING':
            return 'Your company access request is waiting for admin approval.'
        if access == 'REJECTED':
            return 'Your company access request was rejected by the university admin.'
    return None


class ApprovedUserBackend(ModelBackend):
    """Log in with username or email; only approved, active users (BR1)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        User = get_user_model()
        lookup = {'email__iexact': username} if '@' in username else {'username__iexact': username}
        try:
            user = User.objects.get(**lookup)
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            User().set_password(password)  # equalise timing for unknown users
            return None
        if user.check_password(password) and login_block_reason(user) is None:
            return user
        return None

    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and login_block_reason(user) is None
