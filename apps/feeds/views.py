import hmac
import threading

from django.conf import settings
from django.db import close_old_connections
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .importers import run_enabled_feeds


def _run_in_background():
    try:
        run_enabled_feeds()
    finally:
        close_old_connections()


@csrf_exempt
@require_POST
def cron_import(request):
    """Called by a free scheduled GitHub Action. Protected by a shared secret token."""
    token = request.headers.get("X-Cron-Token", "")
    if not settings.CRON_TOKEN or not hmac.compare_digest(token, settings.CRON_TOKEN):
        return JsonResponse({"detail": "Forbidden"}, status=403)
    threading.Thread(target=_run_in_background, daemon=True).start()
    return JsonResponse({"detail": "Import started"}, status=202)


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")
