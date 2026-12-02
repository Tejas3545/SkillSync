from datetime import timedelta

from django import forms
from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import Resume
from apps.core.decorators import recruiter_required, student_required
from apps.jobs.models import Job, SavedJob

from .models import RECRUITER_STAGES, Application, ApplicationEvent, Stage, TrackedApplication
from .services import ApplicationError, apply_to_job, can_manage, change_stage, match_for, stage_counts, withdraw


class TrackedForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TrackedApplication
        fields = ["role", "company", "url", "stage", "applied_on", "notes"]
        labels = {"url": "Link to the listing", "applied_on": "Applied on"}
        widgets = {"applied_on": forms.DateInput(attrs={"type": "date"}), "notes": forms.Textarea(attrs={"rows": 3})}


# Student ---------------------------------------------------------------------------------------


@student_required
def student_dashboard(request):
    user = request.user
    profile = getattr(user, "student_profile", None)
    applications = Application.objects.filter(student=user).select_related("job")
    counts = applications.aggregate(
        total=Count("id"),
        open=Count("id", filter=Q(stage__in=[Stage.APPLIED, Stage.SHORTLISTED])),
        shortlisted=Count("id", filter=Q(stage=Stage.SHORTLISTED)),
        selected=Count("id", filter=Q(stage=Stage.SELECTED)),
    )
    tracked_count = TrackedApplication.objects.filter(student=user).count()
    today = timezone.localdate()
    deadlines = (
        SavedJob.objects.filter(user=user, job__apply_deadline__gte=today, job__status=Job.Status.OPEN)
        .select_related("job")
        .order_by("job__apply_deadline")[:6]
    )
    recommended = []
    if profile and profile.skills.exists():
        skill_ids = list(profile.skills.values_list("pk", flat=True))
        recommended = list(
            Job.objects.visible()
            .for_listing()
            .filter(skills__in=skill_ids)
            .exclude(applications__student=user)
            .annotate(overlap=Count("skills", filter=Q(skills__in=skill_ids), distinct=True))
            .order_by("-overlap", "-created_at")[:6]
        )
    context = {
        "profile": profile,
        "completeness": profile.completeness() if profile else 0,
        "counts": counts,
        "tracked_count": tracked_count,
        "recent": applications[:5],
        "deadlines": deadlines,
        "recommended": recommended,
    }
    return render(request, "applications/student_dashboard.html", context)


@student_required
def my_applications(request):
    applications = (
        Application.objects.filter(student=request.user)
        .select_related("job", "job__company")
        .prefetch_related(Prefetch("events", queryset=ApplicationEvent.objects.order_by("created_at", "pk")))
    )
    stage = request.GET.get("stage", "")
    if stage in Stage.values:
        applications = applications.filter(stage=stage)
    tracked = TrackedApplication.objects.filter(student=request.user).select_related("job")
    return render(
        request,
        "applications/mine.html",
        {
            "applications": applications,
            "tracked": tracked,
            "stage": stage,
            "stages": Stage.choices,
            "tracked_form": TrackedForm(),
            "track_stages": TrackedApplication.TrackStage.choices,
        },
    )


@student_required
@require_POST
def apply(request, slug):
    job = get_object_or_404(Job, slug=slug)
    resume = None
    resume_id = request.POST.get("resume")
    if resume_id:
        resume = Resume.objects.defer("content").filter(pk=resume_id, profile__user=request.user).first()
    try:
        apply_to_job(request.user, job, resume=resume, cover_note=request.POST.get("cover_note", ""))
    except ApplicationError as exc:
        messages.error(request, str(exc))
        return redirect(job.get_absolute_url())
    messages.success(request, "Application sent. You'll see every status change here, live.")
    return redirect("applications:mine")


@student_required
@require_POST
def withdraw_view(request, pk):
    application = get_object_or_404(Application.objects.select_related("job"), pk=pk, student=request.user)
    try:
        withdraw(request.user, application)
        messages.success(request, "Application withdrawn.")
    except ApplicationError as exc:
        messages.error(request, str(exc))
    return redirect("applications:mine")


@student_required
@require_POST
def tracked_add(request):
    form = TrackedForm(request.POST)
    job_slug = request.POST.get("job")
    job = Job.objects.filter(slug=job_slug).first() if job_slug else None
    if form.is_valid():
        if job and TrackedApplication.objects.filter(student=request.user, job=job).exists():
            messages.info(request, "You're already tracking this listing.")
            return redirect("applications:mine")
        tracked = form.save(commit=False)
        tracked.student = request.user
        tracked.job = job
        tracked.save()
        messages.success(request, "Added to your tracker.")
    else:
        messages.error(request, "Add at least the role and the company.")
    return redirect(request.POST.get("return_to") if request.POST.get("return_to", "").startswith("/jobs/") else "applications:mine")


@student_required
@require_POST
def tracked_update(request, pk):
    tracked = get_object_or_404(TrackedApplication, pk=pk, student=request.user)
    stage = request.POST.get("stage")
    if stage in TrackedApplication.TrackStage.values:
        tracked.stage = stage
        tracked.save(update_fields=["stage", "updated_at"])
        messages.success(request, "Tracker updated.")
    return redirect("applications:mine")


@student_required
@require_POST
def tracked_delete(request, pk):
    get_object_or_404(TrackedApplication, pk=pk, student=request.user).delete()
    messages.success(request, "Removed from your tracker.")
    return redirect("applications:mine")


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


@student_required
def deadlines_ics(request):
    """Calendar file with the apply-by dates of saved jobs (works with Google, Apple and Outlook calendars)."""
    saved = SavedJob.objects.filter(user=request.user, job__apply_deadline__isnull=False).select_related("job")
    stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SkillSync//Deadlines//EN", "CALSCALE:GREGORIAN"]
    for item in saved:
        job = item.job
        day = job.apply_deadline
        lines += [
            "BEGIN:VEVENT",
            f"UID:deadline-{job.pk}-{request.user.pk}@skillsync",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)):%Y%m%d}",
            f"SUMMARY:{_ics_escape('Apply by today: ' + job.title + ' at ' + job.company_name)}",
            f"URL:{request.build_absolute_uri(job.get_absolute_url())}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    response = HttpResponse("\r\n".join(lines) + "\r\n", content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="skillsync-deadlines.ics"'
    return response


# Recruiter -------------------------------------------------------------------------------------


@recruiter_required
def recruiter_dashboard(request):
    jobs = (
        Job.objects.filter(posted_by=request.user, origin=Job.Origin.NATIVE)
        .annotate(
            n_total=Count("applications", filter=~Q(applications__stage=Stage.WITHDRAWN)),
            n_new=Count("applications", filter=Q(applications__stage=Stage.APPLIED)),
            n_short=Count("applications", filter=Q(applications__stage=Stage.SHORTLISTED)),
            n_selected=Count("applications", filter=Q(applications__stage=Stage.SELECTED)),
        )
        .order_by("-created_at")
    )
    applications = Application.objects.filter(job__posted_by=request.user)
    week_ago = timezone.now() - timedelta(days=7)
    totals = applications.aggregate(
        total=Count("id", filter=~Q(stage=Stage.WITHDRAWN)),
        new=Count("id", filter=Q(stage=Stage.APPLIED)),
        shortlisted=Count("id", filter=Q(stage=Stage.SHORTLISTED)),
        selected=Count("id", filter=Q(stage=Stage.SELECTED)),
        this_week=Count("id", filter=Q(created_at__gte=week_ago)),
    )
    recent = applications.select_related("job", "student").order_by("-created_at")[:8]
    context = {
        "jobs": jobs,
        "totals": totals,
        "open_jobs": sum(1 for j in jobs if j.status == Job.Status.OPEN),
        "recent": recent,
        "company": request.user.recruiter_profile.company,
    }
    if request.headers.get("X-Partial") == "recent":
        return render(request, "applications/_recent_applicants.html", context)
    return render(request, "applications/recruiter_dashboard.html", context)


@recruiter_required
def pipeline(request, slug):
    job = get_object_or_404(Job, slug=slug, posted_by=request.user, origin=Job.Origin.NATIVE)
    applications = (
        job.applications.exclude(stage=Stage.WITHDRAWN)
        .select_related("student", "student__student_profile")
        .prefetch_related("student__student_profile__skills")
        .order_by("-created_at")
    )
    job_skill_ids = set(job.skills.values_list("pk", flat=True))
    columns = {stage: [] for stage in RECRUITER_STAGES}
    for app in applications:
        profile = getattr(app.student, "student_profile", None)
        if job_skill_ids and profile is not None:
            mine = {s.pk for s in profile.skills.all()}
            app.match_pct = round(100 * len(job_skill_ids & mine) / len(job_skill_ids))
        else:
            app.match_pct = None
        columns[app.stage].append(app)
    board = [{"stage": s.value, "label": s.label, "items": columns[s]} for s in RECRUITER_STAGES]
    withdrawn = job.applications.filter(stage=Stage.WITHDRAWN).count()
    context = {"job": job, "board": board, "counts": stage_counts(job), "withdrawn": withdrawn, "stages": RECRUITER_STAGES}
    if request.headers.get("X-Partial") == "board":
        return render(request, "applications/_board.html", context)
    return render(request, "applications/pipeline.html", context)


@recruiter_required
def candidate(request, pk):
    application = get_object_or_404(
        Application.objects.select_related("job", "student", "student__student_profile", "resume"), pk=pk
    )
    if not can_manage(request.user, application):
        return render(request, "errors/403.html", status=403)
    if request.method == "POST" and "recruiter_note" in request.POST:
        application.recruiter_note = request.POST.get("recruiter_note", "")[:2000]
        application.save(update_fields=["recruiter_note", "updated_at"])
        messages.success(request, "Private note saved.")
        return redirect("applications:candidate", pk=pk)
    profile = getattr(application.student, "student_profile", None)
    context = {
        "application": application,
        "profile": profile,
        "education": profile.education.all() if profile else [],
        "match": match_for(application.student, application.job),
        "events": application.events.select_related("actor"),
        "stages": [(s.value, s.label) for s in RECRUITER_STAGES],
    }
    return render(request, "applications/candidate.html", context)


@recruiter_required
@require_POST
def set_stage(request, pk):
    application = get_object_or_404(Application.objects.select_related("job", "student"), pk=pk)
    wants_json = request.headers.get("Accept", "").startswith("application/json")
    try:
        application = change_stage(request.user, application, request.POST.get("stage", ""), note=request.POST.get("note", ""))
    except ApplicationError as exc:
        if wants_json:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)
        messages.error(request, str(exc))
        return redirect("applications:candidate", pk=pk)
    if wants_json:
        return JsonResponse({"ok": True, "stage": application.stage, "label": Stage(application.stage).label, "counts": stage_counts(application.job)})
    messages.success(request, f"Moved to {Stage(application.stage).label}. The candidate has been notified.")
    target = request.POST.get("return_to", "")
    if target == "pipeline":
        return redirect("applications:pipeline", slug=application.job.slug)
    return redirect("applications:candidate", pk=pk)
