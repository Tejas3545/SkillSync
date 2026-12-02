from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allow only signed-in users with one of the given roles (site admins always pass)."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            user = request.user
            if user.is_site_admin and "admin" in roles:
                return view(request, *args, **kwargs)
            if user.role not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


student_required = role_required("student")
recruiter_required = role_required("recruiter")
staff_required = role_required("admin")
