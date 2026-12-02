"""Business rules shared by the web views and the REST API."""

from dataclasses import dataclass
from datetime import timedelta

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from apps.notifications.services import notify, push_event

from .models import DECIDED_STAGES, OPEN_STAGES, RECRUITER_STAGES, Application, ApplicationEvent, Stage


class ApplicationError(Exception):
    """A rule was broken; the message is safe to show to the user."""


@dataclass
class Match:
    have: list
    missing: list

    @property
    def total(self) -> int:
        return len(self.have) + len(self.missing)

    @property
    def percent(self) -> int:
        return round(100 * len(self.have) / self.total) if self.total else 0


def match_for(user, job) -> Match | None:
    """Transparent skill match: which of the job's skills the student lists, and which are missing."""
    if not user.is_authenticated or not user.is_student or not hasattr(user, "student_profile"):
        return None
    job_skills = list(job.skills.all())
    if not job_skills:
        return None
    mine = set(user.student_profile.skills.values_list("pk", flat=True))
    have = [s for s in job_skills if s.pk in mine]
    missing = [s for s in job_skills if s.pk not in mine]
    return Match(have=have, missing=missing)


def stage_counts_key(job_id: int) -> str:
    return f"stagecounts:{job_id}"


def _invalidate_counts(job_id: int) -> None:
    transaction.on_commit(lambda: cache.delete(stage_counts_key(job_id)))


def apply_to_job(student, job, resume=None, cover_note: str = "") -> Application:
    if not student.is_authenticated or not student.is_student:
        raise ApplicationError("Only student accounts can apply.")
    if not job.is_native:
        raise ApplicationError("This listing is hosted on a partner board. Apply on their site and track it here.")
    if not job.is_accepting:
        raise ApplicationError("This position is no longer accepting applications.")
    profile = getattr(student, "student_profile", None)
    if profile is None:
        raise ApplicationError("Complete your profile before applying.")
    if resume is None:
        resume = profile.primary_resume
    if resume is None:
        raise ApplicationError("Upload a resume to your profile before applying.")
    if resume.profile_id != profile.pk:
        raise ApplicationError("That resume does not belong to you.")
    if Application.objects.filter(student=student, job=job).exists():
        raise ApplicationError("You have already applied to this position.")
    try:
        with transaction.atomic():
            application = Application.objects.create(
                student=student, job=job, resume=resume, cover_note=(cover_note or "").strip()[:2000]
            )
            ApplicationEvent.objects.create(application=application, to_stage=Stage.APPLIED, actor=student)
            if job.posted_by_id:
                notify(
                    job.posted_by,
                    Notification.Kind.NEW_APPLICATION,
                    title=f"New applicant for {job.title}",
                    body=f"{student.display_name} applied.",
                    url=reverse("applications:candidate", args=[application.pk]),
                    data={"application_id": application.pk, "job_id": job.pk},
                )
            _invalidate_counts(job.pk)
    except IntegrityError as exc:
        raise ApplicationError("You have already applied to this position.") from exc
    return application


def can_manage(user, application: Application) -> bool:
    return bool(
        user.is_authenticated
        and (user.is_site_admin or (user.is_recruiter and application.job.posted_by_id == user.pk))
    )


def change_stage(actor, application: Application, to_stage: str, note: str = "") -> Application:
    if not can_manage(actor, application):
        raise ApplicationError("You can only manage applications for your own postings.")
    if to_stage not in RECRUITER_STAGES:
        raise ApplicationError("That status is not available.")
    if application.stage == Stage.WITHDRAWN:
        raise ApplicationError("The candidate withdrew this application.")
    if application.stage == to_stage:
        return application
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(pk=application.pk)
        if locked.stage == Stage.WITHDRAWN:
            raise ApplicationError("The candidate withdrew this application.")
        from_stage = locked.stage
        locked.stage = to_stage
        locked.save(update_fields=["stage", "updated_at"])
        ApplicationEvent.objects.create(
            application=locked, from_stage=from_stage, to_stage=to_stage, actor=actor, note=(note or "")[:280]
        )
        label = Stage(to_stage).label
        notify(
            locked.student,
            Notification.Kind.STATUS,
            title=f"{label}: {locked.job.title}",
            body=f"{locked.job.company_name} updated your application to {label}.",
            url=reverse("applications:mine") + f"#application-{locked.pk}",
            data={"application_id": locked.pk, "stage": to_stage, "label": label},
        )
        _invalidate_counts(locked.job_id)
        recruiter_id = locked.job.posted_by_id
        if recruiter_id and recruiter_id != actor.pk:
            transaction.on_commit(
                lambda: push_event(recruiter_id, {"type": "pipeline", "application_id": locked.pk, "stage": to_stage})
            )
    application.stage = to_stage
    return locked


def withdraw(student, application: Application) -> Application:
    if application.student_id != student.pk:
        raise ApplicationError("You can only withdraw your own applications.")
    if application.stage not in OPEN_STAGES:
        raise ApplicationError("Only open applications can be withdrawn.")
    with transaction.atomic():
        from_stage = application.stage
        application.stage = Stage.WITHDRAWN
        application.save(update_fields=["stage", "updated_at"])
        ApplicationEvent.objects.create(application=application, from_stage=from_stage, to_stage=Stage.WITHDRAWN, actor=student)
        if application.job.posted_by_id:
            notify(
                application.job.posted_by,
                Notification.Kind.WITHDRAWN,
                title=f"Application withdrawn for {application.job.title}",
                body=f"{student.display_name} withdrew.",
                url=reverse("applications:pipeline", args=[application.job.slug]),
                data={"application_id": application.pk, "job_id": application.job_id},
            )
        _invalidate_counts(application.job_id)
    return application


def stage_counts(job) -> dict:
    def produce():
        counts = {s.value: 0 for s in Stage}
        for row in job.applications.values_list("stage", flat=True):
            counts[row] = counts.get(row, 0) + 1
        counts["total"] = sum(v for k, v in counts.items() if k != Stage.WITHDRAWN)
        return counts

    key = stage_counts_key(job.pk)
    value = cache.get(key)
    if value is None:
        value = produce()
        cache.set(key, value, 60)
    return value


def response_rate(company) -> int | None:
    """Share of applications older than 7 days that got a decision. Shown only with enough data."""
    key = f"response_rate:{company.pk}"
    value = cache.get(key)
    if value is not None:
        return value if value >= 0 else None
    cutoff = timezone.now() - timedelta(days=7)
    qs = Application.objects.filter(job__company=company, created_at__lte=cutoff).exclude(stage=Stage.WITHDRAWN)
    total = qs.count()
    rate = round(100 * qs.filter(stage__in=DECIDED_STAGES).count() / total) if total >= 5 else -1
    cache.set(key, rate, 600)
    return rate if rate >= 0 else None
