from django.conf import settings


def site(request):
    unread = 0
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        unread = user.notifications.filter(read_at__isnull=True).count()
    return {
        "SITE_NAME": settings.SITE_NAME,
        "GRIEVANCE_EMAIL": settings.GRIEVANCE_EMAIL,
        "unread_count": unread,
        "ADMIN_URL": settings.ADMIN_URL if user is not None and user.is_authenticated and user.is_staff else "",
    }
