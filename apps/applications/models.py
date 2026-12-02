from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Stage(models.TextChoices):
    APPLIED = "applied", "Applied"
    SHORTLISTED = "shortlisted", "Shortlisted"
    REJECTED = "rejected", "Rejected"
    SELECTED = "selected", "Selected"
    WITHDRAWN = "withdrawn", "Withdrawn"


RECRUITER_STAGES = [Stage.APPLIED, Stage.SHORTLISTED, Stage.SELECTED, Stage.REJECTED]
OPEN_STAGES = [Stage.APPLIED, Stage.SHORTLISTED]
DECIDED_STAGES = [Stage.SHORTLISTED, Stage.SELECTED, Stage.REJECTED]


class Application(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="applications")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="applications")
    resume = models.ForeignKey("accounts.Resume", null=True, blank=True, on_delete=models.SET_NULL, related_name="applications")
    cover_note = models.TextField(blank=True, max_length=2000)
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.APPLIED)
    recruiter_note = models.TextField(blank=True, max_length=2000, help_text="Private to the recruiter.")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["student", "job"], name="uniq_application")]
        indexes = [
            models.Index(fields=["student", "stage"], name="app_student_stage"),
            models.Index(fields=["job", "stage", "-created_at"], name="app_job_stage_created"),
        ]

    def __str__(self) -> str:
        return f"{self.student} → {self.job}"

    def get_absolute_url(self) -> str:
        return reverse("applications:candidate", args=[self.pk])

    @property
    def is_open(self) -> bool:
        return self.stage in OPEN_STAGES

    def steps(self) -> list[dict]:
        """Three-step progress for the student timeline: Applied, Shortlisted, Decision."""
        dates = {}
        for event in self.events.all():
            dates[event.to_stage] = event.created_at
        stage = self.stage
        final = stage in (Stage.SELECTED, Stage.REJECTED, Stage.WITHDRAWN)
        shortlisted_reached = Stage.SHORTLISTED in dates and stage != Stage.APPLIED
        decision_label = {
            Stage.SELECTED: "Selected",
            Stage.REJECTED: "Not taken forward",
            Stage.WITHDRAWN: "Withdrawn",
        }.get(stage, "Decision")
        return [
            {"label": "Applied", "date": dates.get(Stage.APPLIED, self.created_at), "state": "now" if stage == Stage.APPLIED else "done"},
            {
                "label": "Shortlisted",
                "date": dates.get(Stage.SHORTLISTED) if shortlisted_reached else None,
                "state": "now" if stage == Stage.SHORTLISTED else ("done" if shortlisted_reached else ""),
            },
            {
                "label": decision_label,
                "date": dates.get(stage) if final else None,
                "state": ("bad" if stage in (Stage.REJECTED, Stage.WITHDRAWN) else "now") if final else "",
            },
        ]


class ApplicationEvent(models.Model):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="events")
    from_stage = models.CharField(max_length=12, choices=Stage.choices, blank=True)
    to_stage = models.CharField(max_length=12, choices=Stage.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    note = models.CharField(max_length=280, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "pk"]


class TrackedApplication(models.Model):
    """A student's own record of an application made outside SkillSync (partner listings or elsewhere)."""

    class TrackStage(models.TextChoices):
        SAVED = "saved", "Saved"
        APPLIED = "applied", "Applied"
        INTERVIEW = "interview", "Interviewing"
        OFFER = "offer", "Offer"
        REJECTED = "rejected", "Rejected"

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tracked_applications")
    job = models.ForeignKey("jobs.Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="tracked_by")
    company = models.CharField(max_length=160)
    role = models.CharField(max_length=160)
    url = models.URLField(max_length=600, blank=True)
    stage = models.CharField(max_length=10, choices=TrackStage.choices, default=TrackStage.APPLIED)
    applied_on = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True, max_length=2000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-applied_on", "-pk"]

    def __str__(self) -> str:
        return f"{self.role} at {self.company}"
