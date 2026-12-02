from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST


@login_required
def inbox(request):
    page = Paginator(request.user.notifications.all(), 30).get_page(request.GET.get("page"))
    response = render(request, "notifications/inbox.html", {"page": page})
    request.user.notifications.filter(read_at__isnull=True, pk__in=[n.pk for n in page]).update(read_at=timezone.now())
    return response


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    if request.headers.get("Accept", "").startswith("application/json"):
        return JsonResponse({"unread": 0})
    return redirect("notifications:inbox")


@login_required
def unread(request):
    """Polling fallback when the WebSocket can't connect."""
    qs = request.user.notifications.filter(read_at__isnull=True)
    since = request.GET.get("since")
    items = qs.filter(pk__gt=int(since)) if since and since.isdigit() else qs.none()
    return JsonResponse({"unread": qs.count(), "items": [n.as_payload() for n in items[:10]]})
