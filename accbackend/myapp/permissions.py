# ============================================================
# Permission classes
# ============================================================
# Posting and reversing are privileged. Viewing is allowed to any
# authenticated user. Adjust roles to your auth setup (groups, etc.).
# ============================================================

from rest_framework import permissions
from profiles.permissions import user_role


class IsBursarOrReadOnly(permissions.BasePermission):
    """
    Any authenticated user can read.
    Only users in group 'Bursar' or 'Accountant' can post/reverse.
    Superusers can do anything.
    """

    POSTING_GROUPS = ('Bursar', 'Accountant')

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        if request.user.is_superuser:
            return True
        return (
            request.user.groups.filter(name__in=self.POSTING_GROUPS).exists()
            or user_role(request.user) in ('BURSAR', 'SCHOOL_ADMIN', 'PRINCIPAL')
        )