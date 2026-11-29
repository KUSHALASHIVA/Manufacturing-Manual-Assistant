from rest_framework.permissions import BasePermission


def role_required(*roles):
    """Server-side role gate: only authenticated users whose role is in `roles` pass."""
    class _Role(BasePermission):
        message = "Your role is not allowed to perform this action."

        def has_permission(self, request, view):
            u = request.user
            return bool(u and u.is_authenticated and u.role in roles)

    _Role.__name__ = "Role_" + "_".join(roles)
    return _Role
