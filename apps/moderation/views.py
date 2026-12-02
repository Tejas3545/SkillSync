from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.jobs.models import Job

from .forms import ReportForm
from .models import Report


@login_required
@require_POST
def report_job(request, slug):
    job = get_object_or_404(Job, slug=slug)
    form = ReportForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a reason for the report.")
    elif Report.objects.filter(reporter=request.user, job=job, status=Report.Status.OPEN).exists():
        messages.info(request, "You've already reported this listing. Moderators will review it.")
    else:
        report = form.save(commit=False)
        report.reporter = request.user
        report.job = job
        report.save()
        messages.success(request, "Thanks. Moderators will review this listing.")
    return redirect(job.get_absolute_url())
