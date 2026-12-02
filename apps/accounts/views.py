from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST

from apps.applications.models import Application
from apps.core.decorators import recruiter_required, student_required

from .forms import (
    CompanyForm,
    DeleteAccountForm,
    EducationForm,
    LoginForm,
    RecruiterProfileForm,
    RegisterForm,
    ResumeUploadForm,
    StudentProfileForm,
)
from .models import EducationEntry, Resume, ResumeAccessLog, StudentProfile, resume_sha


def _client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")


def register(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    form = RegisterForm(request.POST or None, initial={"role": request.GET.get("role", "student")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Welcome to SkillSync. Let's set up your profile.")
        if user.is_recruiter:
            return redirect("accounts:company")
        return redirect("accounts:profile")
    return render(request, "accounts/register.html", {"form": form})


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def _key(self):
        return f"login-attempts:{_client_ip(self.request)}"

    def post(self, request, *args, **kwargs):
        attempts = cache.get(self._key(), 0)
        if attempts >= settings.LOGIN_ATTEMPT_LIMIT:
            form = self.get_form_class()(request=self.request)
            return self.render_to_response(self.get_context_data(form=form, throttled=True), status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._key()
        if cache.add(key, 1, settings.LOGIN_ATTEMPT_WINDOW) is False:
            try:
                cache.incr(key)
            except ValueError:
                cache.set(key, 1, settings.LOGIN_ATTEMPT_WINDOW)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have signed out.")
    return redirect("core:home")


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/emails/password_reset.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


# Student profile -----------------------------------------------------------------------------


def _student_profile(user) -> StudentProfile:
    profile, _ = StudentProfile.objects.get_or_create(user=user)
    return profile


@student_required
def profile(request):
    profile = _student_profile(request.user)
    form = StudentProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("accounts:profile")
    context = {
        "form": form,
        "profile": profile,
        "education": profile.education.all(),
        "education_form": EducationForm(),
        "resumes": profile.resumes.defer("content"),
        "resume_form": ResumeUploadForm(),
        "completeness": profile.completeness(),
    }
    return render(request, "accounts/profile.html", context)


@student_required
@require_POST
def education_add(request):
    profile = _student_profile(request.user)
    form = EducationForm(request.POST)
    if form.is_valid():
        entry = form.save(commit=False)
        entry.profile = profile
        entry.save()
        messages.success(request, "Education added.")
    else:
        errors = "; ".join(f"{form.fields[f].label if f in form.fields else 'Form'}: {' '.join(e)}" for f, e in form.errors.items())
        messages.error(request, f"Education not saved. {errors}")
    return redirect(reverse("accounts:profile") + "#education")


@student_required
@require_POST
def education_delete(request, pk):
    entry = get_object_or_404(EducationEntry, pk=pk, profile__user=request.user)
    entry.delete()
    messages.success(request, "Education entry removed.")
    return redirect(reverse("accounts:profile") + "#education")


@student_required
@require_POST
def resume_upload(request):
    profile = _student_profile(request.user)
    form = ResumeUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect(reverse("accounts:profile") + "#resumes")
    if profile.resumes.count() >= 5:
        messages.error(request, "You can keep up to 5 resumes. Delete an old one first.")
        return redirect(reverse("accounts:profile") + "#resumes")
    upload = form.cleaned_data["file"]
    data = upload.read()
    with transaction.atomic():
        is_first = not profile.resumes.exists()
        Resume.objects.create(
            profile=profile,
            original_name=upload.name[-160:],
            content=data,
            size=len(data),
            sha256=resume_sha(data),
            is_primary=is_first,
        )
    messages.success(request, "Resume uploaded.")
    return redirect(reverse("accounts:profile") + "#resumes")


@student_required
@require_POST
def resume_primary(request, pk):
    resume = get_object_or_404(Resume.objects.defer("content"), pk=pk, profile__user=request.user)
    with transaction.atomic():
        Resume.objects.filter(profile=resume.profile).update(is_primary=False)
        Resume.objects.filter(pk=resume.pk).update(is_primary=True)
    messages.success(request, f"{resume.original_name} is now your main resume.")
    return redirect(reverse("accounts:profile") + "#resumes")


@student_required
@require_POST
def resume_delete(request, pk):
    resume = get_object_or_404(Resume.objects.defer("content"), pk=pk, profile__user=request.user)
    was_primary = resume.is_primary
    profile = resume.profile
    resume.delete()
    if was_primary:
        nxt = profile.resumes.defer("content").first()
        if nxt:
            Resume.objects.filter(pk=nxt.pk).update(is_primary=True)
    messages.success(request, "Resume deleted.")
    return redirect(reverse("accounts:profile") + "#resumes")


def can_view_resume(user, resume: Resume) -> bool:
    if not user.is_authenticated:
        return False
    if resume.profile.user_id == user.pk or user.is_site_admin:
        return True
    if user.is_recruiter:
        applied_to_me = Application.objects.filter(
            student_id=resume.profile.user_id, job__posted_by=user
        ).exists()
        if applied_to_me:
            return True
        company = getattr(getattr(user, "recruiter_profile", None), "company", None)
        return bool(
            resume.profile.visibility == StudentProfile.Visibility.RECRUITERS and company and company.is_verified
        )
    return False


@login_required
def resume_view(request, pk):
    resume = get_object_or_404(Resume.objects.select_related("profile"), pk=pk)
    if not can_view_resume(request.user, resume):
        raise PermissionDenied
    if resume.profile.user_id != request.user.pk:
        ResumeAccessLog.objects.create(resume=resume, viewer=request.user)
    response = HttpResponse(bytes(resume.content), content_type="application/pdf")
    safe_name = "".join(c for c in resume.original_name if c.isalnum() or c in "._- ")[:120] or "resume.pdf"
    response["Content-Disposition"] = f'inline; filename="{safe_name}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# Recruiter company --------------------------------------------------------------------------


@recruiter_required
def company(request):
    rprofile = request.user.recruiter_profile
    company_form = CompanyForm(request.POST or None, instance=rprofile.company, prefix="company")
    profile_form = RecruiterProfileForm(request.POST or None, instance=rprofile, prefix="me")
    if request.method == "POST" and company_form.is_valid() and profile_form.is_valid():
        company_form.save()
        profile_form.save()
        rprofile.refresh_verification()
        messages.success(request, "Company details saved.")
        return redirect("accounts:company")
    return render(
        request,
        "accounts/company.html",
        {"company_form": company_form, "profile_form": profile_form, "company": rprofile.company},
    )


# Data rights --------------------------------------------------------------------------------


@login_required
def account(request):
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        logout(request)
        with transaction.atomic():
            rprofile = getattr(user, "recruiter_profile", None)
            company = rprofile.company if rprofile else None
            user.delete()
            if company and not company.recruiters.exists():
                company.delete()
        messages.success(request, "Your account and all your data have been deleted.")
        return redirect("core:home")
    return render(request, "accounts/account.html", {"form": form})


@login_required
def export_data(request):
    user = request.user
    data = {
        "account": {
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "joined": user.date_joined.isoformat(),
        }
    }
    if user.is_student and hasattr(user, "student_profile"):
        p = user.student_profile
        data["profile"] = {
            "headline": p.headline,
            "about": p.about,
            "phone": p.phone,
            "location": str(p.location) if p.location else "",
            "portfolio_url": p.portfolio_url,
            "visibility": p.visibility,
            "skills": list(p.skills.values_list("name", flat=True)),
            "education": list(p.education.values("institution", "degree", "field_of_study", "start_year", "end_year", "grade")),
            "resumes": [
                {"name": r.original_name, "size": r.size, "uploaded_at": r.uploaded_at.isoformat(), "sha256": r.sha256}
                for r in p.resumes.defer("content")
            ],
        }
        data["applications"] = [
            {
                "job": a.job.title,
                "company": a.job.company_name,
                "stage": a.stage,
                "applied_at": a.created_at.isoformat(),
                "history": [{"to": e.to_stage, "at": e.created_at.isoformat()} for e in a.events.all()],
            }
            for a in user.applications.select_related("job").prefetch_related("events")
        ]
        data["tracked"] = list(user.tracked_applications.values("company", "role", "url", "stage", "applied_on", "notes"))
    if user.is_recruiter and hasattr(user, "recruiter_profile"):
        data["company"] = {"name": user.recruiter_profile.company.name, "website": user.recruiter_profile.company.website}
        data["jobs"] = list(user.jobs_posted.values("title", "status", "created_at"))
    response = JsonResponse(data, json_dumps_params={"indent": 2})
    response["Content-Disposition"] = 'attachment; filename="skillsync-my-data.json"'
    return response
