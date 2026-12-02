from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponseServerError
from django.shortcuts import redirect, render
from django.template.loader import get_template

from apps.core.cache import JOBS_VERSION_KEY, cached, make_key
from apps.jobs.models import Job


def _home_data():
    visible = Job.objects.visible()
    native = list(visible.native().for_listing()[:6])
    external = list(visible.external().for_listing()[: max(0, 8 - len(native))])
    hiring = list(
        visible.values("company_name").annotate(n=Count("id")).order_by("-n", "company_name").values_list("company_name", flat=True)[:24]
    )
    return {
        "featured": native + external,
        "stats": {
            "open": visible.count(),
            "internships": visible.filter(job_type=Job.Type.INTERNSHIP).count(),
            "companies": visible.values("company_name").distinct().count(),
            "native": visible.native().count(),
        },
        "hiring": hiring,
    }


def home(request):
    data = cached(make_key("home", JOBS_VERSION_KEY), _home_data, timeout=600)
    return render(request, "core/home.html", data)


@login_required
def dashboard(request):
    user = request.user
    if user.is_site_admin:
        return redirect("console:overview")
    if user.is_recruiter:
        return redirect("applications:recruiter_dashboard")
    return redirect("applications:student_dashboard")


def about_data(request):
    return render(request, "core/about_data.html")


def privacy(request):
    return render(request, "core/privacy.html")


def terms(request):
    return render(request, "core/terms.html")


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    # Rendered without context processors so it works even when the database is unavailable.
    return HttpResponseServerError(get_template("errors/500.html").render())
