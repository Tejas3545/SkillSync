from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from apps.applications.models import Application, TrackedApplication
from apps.applications.services import match_for, response_rate
from apps.core.cache import JOBS_VERSION_KEY, TAXONOMY_VERSION_KEY, cached, make_key
from apps.accounts.models import Company
from apps.core.decorators import recruiter_required
from apps.moderation.forms import ReportForm
from apps.taxonomy.models import Category, Location

from .forms import SORTS, JobForm
from .models import Job, SavedJob
from .search import search_jobs

PAGE_SIZE = 20


def _filters_from(request) -> dict:
    get = request.GET
    sort = get.get("sort", "")
    q = get.get("q", "").strip()[:100]
    if sort not in SORTS:
        sort = "relevance" if q else "newest"
    return {
        "q": q,
        "type": get.get("type", "") if get.get("type") in Job.Type.values else "",
        "mode": get.get("mode", "") if get.get("mode") in Job.WorkMode.values else "",
        "category": get.get("category", "")[:90],
        "location": get.get("location", "")[:140],
        "skill": get.get("skill", "")[:90],
        "origin": get.get("origin", "") if get.get("origin") in Job.Origin.values else "",
        "paid": "1" if get.get("paid") == "1" else "",
        "sort": sort,
    }


def filtered_jobs(filters: dict):
    qs = Job.objects.visible()
    if filters["type"]:
        qs = qs.filter(job_type=filters["type"])
    if filters["mode"]:
        qs = qs.filter(work_mode=filters["mode"])
    if filters["category"]:
        qs = qs.filter(category__slug=filters["category"])
    if filters["location"]:
        qs = qs.filter(location__slug=filters["location"])
    if filters["skill"]:
        qs = qs.filter(skills__slug=filters["skill"])
    if filters["origin"]:
        qs = qs.filter(origin=filters["origin"])
    if filters["paid"]:
        qs = qs.filter(is_unpaid=False).filter(Q(pay_min__isnull=False) | Q(pay_max__isnull=False))
    if filters["q"]:
        qs = search_jobs(qs, filters["q"])
        if filters["sort"] == "relevance":
            return qs
    if filters["sort"] == "deadline":
        qs = qs.order_by(F("apply_deadline").asc(nulls_last=True), "-created_at")
    elif filters["sort"] == "pay":
        qs = qs.order_by(F("pay_max").desc(nulls_last=True), "-created_at")
    else:
        qs = qs.order_by("-created_at")
    if filters["skill"]:
        qs = qs.distinct()
    return qs


def _facets():
    def produce():
        visible = Job.objects.visible()
        categories = list(
            Category.objects.filter(jobs__in=visible).annotate(n=Count("jobs", distinct=True)).order_by("-n", "name").values("name", "slug", "n")
        )
        locations = list(
            Location.objects.filter(jobs__in=visible, kind=Location.Kind.CITY)
            .annotate(n=Count("jobs", distinct=True))
            .order_by("-n", "name")
            .values("name", "state", "slug", "n")[:40]
        )
        return {"categories": categories, "locations": locations}

    return cached(make_key("facets", JOBS_VERSION_KEY), produce, timeout=600)


def job_list(request):
    filters = _filters_from(request)
    try:
        page_number = max(1, int(request.GET.get("page", 1)))
    except ValueError:
        page_number = 1

    def produce():
        ids = list(filtered_jobs(filters).values_list("id", flat=True)[:1000])
        return ids

    ids = cached(make_key("joblist", JOBS_VERSION_KEY, filters), produce, timeout=300)
    paginator = Paginator(ids, PAGE_SIZE)
    page = paginator.get_page(page_number)
    jobs_by_id = Job.objects.for_listing().in_bulk(list(page.object_list))
    jobs = [jobs_by_id[i] for i in page.object_list if i in jobs_by_id]
    saved_ids = set()
    if request.user.is_authenticated:
        saved_ids = set(SavedJob.objects.filter(user=request.user, job_id__in=[j.pk for j in jobs]).values_list("job_id", flat=True))
    context = {
        "jobs": jobs,
        "page": page,
        "total": paginator.count,
        "filters": filters,
        "facets": _facets(),
        "sorts": SORTS,
        "types": Job.Type.choices,
        "modes": Job.WorkMode.choices,
        "saved_ids": saved_ids,
        "active_filter_count": sum(1 for k, v in filters.items() if v and k not in ("sort", "q")),
        "querystring": urlencode({k: v for k, v in filters.items() if v and k != "sort"}),
    }
    template = "jobs/_results.html" if request.headers.get("X-Partial") == "results" else "jobs/list.html"
    return render(request, template, context)


def job_detail(request, slug):
    job = get_object_or_404(Job.objects.select_related("company", "category", "location", "posted_by"), slug=slug)
    user = request.user
    is_owner = user.is_authenticated and job.posted_by_id == user.pk
    if job.status in (Job.Status.DRAFT, Job.Status.REMOVED) and not (is_owner or (user.is_authenticated and user.is_site_admin)):
        raise Http404
    application = tracked = None
    saved = False
    if user.is_authenticated:
        saved = SavedJob.objects.filter(user=user, job=job).exists()
        if user.is_student:
            application = Application.objects.filter(student=user, job=job).first()
            tracked = TrackedApplication.objects.filter(student=user, job=job).first()
    profile = getattr(user, "student_profile", None) if user.is_authenticated else None
    context = {
        "job": job,
        "skills": list(job.skills.all()),
        "match": match_for(user, job),
        "application": application,
        "tracked": tracked,
        "saved": saved,
        "is_owner": is_owner,
        "resumes": profile.resumes.defer("content") if profile else [],
        "rate": response_rate(job.company) if job.company_id else None,
        "report_form": ReportForm(),
        "similar": Job.objects.visible().for_listing().filter(category=job.category).exclude(pk=job.pk)[:4] if job.category_id else [],
    }
    return render(request, "jobs/detail.html", context)


def company_detail(request, slug):
    company = get_object_or_404(Company.objects.select_related("location"), slug=slug)
    jobs = Job.objects.visible().for_listing().filter(company=company)
    return render(request, "jobs/company.html", {"company": company, "jobs": jobs, "rate": response_rate(company)})


@login_required
@require_POST
def toggle_save(request, slug):
    job = get_object_or_404(Job, slug=slug)
    saved, created = SavedJob.objects.get_or_create(user=request.user, job=job)
    if not created:
        saved.delete()
    if request.headers.get("Accept", "").startswith("application/json"):
        return JsonResponse({"saved": created})
    messages.success(request, "Saved for later." if created else "Removed from saved.")
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = job.get_absolute_url()
    return redirect(target)


@login_required
def saved_jobs(request):
    saved = list(SavedJob.objects.filter(user=request.user).select_related("job", "job__company", "job__location"))
    return render(request, "jobs/saved.html", {"saved": saved, "saved_ids": {s.job_id for s in saved}})


@recruiter_required
def job_create(request):
    form = JobForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        job = form.save_for(request.user)
        messages.success(request, "Your listing is live." if job.status == Job.Status.OPEN else "Draft saved.")
        return redirect("applications:pipeline", slug=job.slug)
    return render(request, "jobs/form.html", {"form": form, "creating": True})


@recruiter_required
def job_edit(request, slug):
    job = get_object_or_404(Job, slug=slug, posted_by=request.user, origin=Job.Origin.NATIVE)
    if job.status == Job.Status.REMOVED:
        messages.error(request, "This listing was removed by moderators and can't be edited.")
        return redirect("applications:recruiter_dashboard")
    form = JobForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        form.save_for(request.user)
        messages.success(request, "Listing updated.")
        return redirect("applications:pipeline", slug=job.slug)
    return render(request, "jobs/form.html", {"form": form, "job": job, "creating": False})


@recruiter_required
@require_POST
def job_close(request, slug):
    job = get_object_or_404(Job, slug=slug, posted_by=request.user, origin=Job.Origin.NATIVE)
    if job.status == Job.Status.OPEN:
        job.status = Job.Status.CLOSED
        messages.success(request, "Applications are now closed for this listing.")
    elif job.status in (Job.Status.CLOSED, Job.Status.DRAFT):
        job.status = Job.Status.OPEN
        messages.success(request, "The listing is open again.")
    job.save(update_fields=["status", "updated_at"])
    return redirect("applications:pipeline", slug=job.slug)


@recruiter_required
@require_POST
def job_delete(request, slug):
    job = get_object_or_404(Job, slug=slug, posted_by=request.user, origin=Job.Origin.NATIVE)
    if job.applications.exists():
        messages.error(request, "This listing has applicants, so it can only be closed, not deleted.")
        return redirect("applications:pipeline", slug=job.slug)
    job.delete()
    messages.success(request, "Listing deleted.")
    return redirect("applications:recruiter_dashboard")


def taxonomy_suggestions():
    from apps.taxonomy.models import Skill

    return cached(
        make_key("skills", TAXONOMY_VERSION_KEY),
        lambda: list(Skill.objects.annotate(n=Coalesce(Count("jobs"), 0)).order_by("-n", "name").values_list("name", flat=True)[:400]),
        timeout=3600,
    )
