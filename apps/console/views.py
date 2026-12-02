from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Company, User
from apps.applications.models import Application, Stage
from apps.core.decorators import staff_required
from apps.feeds.importers import IMPORTERS
from apps.feeds.models import FeedRun
from apps.jobs.models import Job
from apps.moderation.models import Report
from apps.notifications.models import Notification
from apps.notifications.services import notify


def _safe_return(request, fallback: str):
    target = request.POST.get("return_to", "")
    return target if target.startswith("/console/") else fallback


@staff_required
def overview(request):
    now = timezone.now()
    since = now - timedelta(days=13)
    daily = (
        Application.objects.filter(created_at__gte=since)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(n=Count("id"))
        .order_by("day")
    )
    by_day = {row["day"]: row["n"] for row in daily}
    days = [(timezone.localdate() - timedelta(days=i)) for i in range(13, -1, -1)]
    series = [{"day": d, "n": by_day.get(d, 0)} for d in days]
    peak = max([s["n"] for s in series] + [1])
    users = User.objects.aggregate(
        students=Count("id", filter=Q(role=User.Role.STUDENT)),
        recruiters=Count("id", filter=Q(role=User.Role.RECRUITER)),
        new_week=Count("id", filter=Q(date_joined__gte=now - timedelta(days=7))),
    )
    jobs = Job.objects.aggregate(
        native_open=Count("id", filter=Q(origin=Job.Origin.NATIVE, status=Job.Status.OPEN)),
        external_open=Count("id", filter=Q(origin=Job.Origin.EXTERNAL, status=Job.Status.OPEN)),
        removed=Count("id", filter=Q(status=Job.Status.REMOVED)),
    )
    apps = Application.objects.aggregate(total=Count("id"), selected=Count("id", filter=Q(stage=Stage.SELECTED)))
    context = {
        "users": users,
        "jobs": jobs,
        "apps": apps,
        "series": series,
        "peak": peak,
        "open_reports": Report.objects.filter(status=Report.Status.OPEN).count(),
        "unverified_companies": Company.objects.filter(is_verified=False, recruiters__isnull=False).distinct().count(),
        "last_runs": [run for run in (FeedRun.objects.filter(source=s).first() for s in IMPORTERS) if run],
    }
    return render(request, "console/overview.html", context)


@staff_required
def users(request):
    qs = User.objects.all().select_related("recruiter_profile__company")
    role = request.GET.get("role", "")
    if role in User.Role.values:
        qs = qs.filter(role=role)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(full_name__icontains=q))
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(request, "console/users.html", {"page": page, "role": role, "q": q, "roles": User.Role.choices})


@staff_required
@require_POST
def user_toggle(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk or target.is_superuser:
        messages.error(request, "This account can't be deactivated from the console.")
    else:
        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        state = "reactivated" if target.is_active else "deactivated"
        messages.success(request, f"{target.email} {state}.")
    return redirect(_safe_return(request, "console:users"))


@staff_required
def companies(request):
    qs = Company.objects.annotate(n_recruiters=Count("recruiters", distinct=True), n_jobs=Count("jobs", distinct=True))
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(request, "console/companies.html", {"page": page})


@staff_required
@require_POST
def company_verify(request, pk):
    company = get_object_or_404(Company, pk=pk)
    company.is_verified = not company.is_verified
    company.save(update_fields=["is_verified"])
    state = "verified" if company.is_verified else "unverified"
    messages.success(request, f"{company.name} is now {state}.")
    return redirect("console:companies")


@staff_required
def jobs(request):
    qs = Job.objects.select_related("company", "posted_by").annotate(
        n_reports=Count("reports", filter=Q(reports__status=Report.Status.OPEN))
    )
    origin = request.GET.get("origin", "")
    if origin in Job.Origin.values:
        qs = qs.filter(origin=origin)
    status = request.GET.get("status", "")
    if status in Job.Status.values:
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(company_name__icontains=q))
    page = Paginator(qs.order_by("-n_reports", "-created_at"), 40).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "origin": origin,
        "status": status,
        "q": q,
        "origins": Job.Origin.choices,
        "statuses": Job.Status.choices,
    }
    return render(request, "console/jobs.html", context)


def set_removed(job, removed: bool):
    job.status = Job.Status.REMOVED if removed else Job.Status.OPEN
    job.save(update_fields=["status", "updated_at"])
    if job.posted_by_id and removed:
        notify(
            job.posted_by,
            Notification.Kind.MODERATION,
            title=f"Your listing was removed: {job.title}",
            body="Moderators removed it after a review. Contact the grievance officer if you think this is a mistake.",
            url=job.get_absolute_url(),
        )


@staff_required
@require_POST
def job_moderate(request, pk):
    job = get_object_or_404(Job, pk=pk)
    remove = request.POST.get("action") == "remove"
    set_removed(job, remove)
    state = "removed" if remove else "restored"
    messages.success(request, f"{job.title}: {state}.")
    return redirect(_safe_return(request, "console:jobs"))


@staff_required
def reports(request):
    status = request.GET.get("status", Report.Status.OPEN)
    qs = Report.objects.select_related("job", "reporter", "resolved_by")
    if status in Report.Status.values:
        qs = qs.filter(status=status)
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(request, "console/reports.html", {"page": page, "status": status, "statuses": Report.Status.choices})


@staff_required
@require_POST
def report_resolve(request, pk):
    report = get_object_or_404(Report.objects.select_related("job"), pk=pk)
    if request.POST.get("action") == "remove":
        set_removed(report.job, True)
        Report.objects.filter(job=report.job, status=Report.Status.OPEN).update(
            status=Report.Status.ACTIONED, resolved_by=request.user, resolved_at=timezone.now()
        )
        messages.success(request, "Listing removed and related reports closed.")
    else:
        report.status = Report.Status.DISMISSED
        report.resolved_by = request.user
        report.resolved_at = timezone.now()
        report.save()
        messages.success(request, "Report dismissed.")
    return redirect("console:reports")


@staff_required
def feeds(request):
    runs = FeedRun.objects.all()[:40]
    counts = (
        Job.objects.filter(origin=Job.Origin.EXTERNAL)
        .values("source")
        .annotate(open=Count("id", filter=Q(status=Job.Status.OPEN)), total=Count("id"))
        .order_by("source")
    )
    return render(request, "console/feeds.html", {"runs": runs, "counts": counts, "sources": list(IMPORTERS)})


@staff_required
@require_POST
def feeds_run(request):
    source = request.POST.get("source")
    importer = IMPORTERS.get(source)
    if not importer:
        messages.error(request, "Unknown source.")
        return redirect("console:feeds")
    run = importer().run(force=request.POST.get("force") == "1")
    if run.ok:
        summary = f"{source}: {run.created} new, {run.updated} updated, {run.expired} closed. {run.error}"
        messages.success(request, summary.strip())
    else:
        messages.error(request, f"{source} failed: {run.error}")
    return redirect("console:feeds")
