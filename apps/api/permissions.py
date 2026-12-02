from rest_framework.permissions import BasePermission


class IsRecruiter(BasePermission):
    message = "Only recruiter accounts can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_recruiter and hasattr(user, "recruiter_profile"))


class IsStudent(BasePermission):
    message = "Only student accounts can do this."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_student)
