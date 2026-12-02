from django.conf import settings
from django.db import models


class Report(models.Model):
    class Reason(models.TextChoices):
        SCAM = "scam", "Looks like a scam or asks for payment"
        MISLEADING = "misleading", "Misleading pay or details"
        INAPPROPRIATE = "inappropriate", "Inappropriate or offensive"
        EXPIRED = "expired", "Position is no longer available"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACTIONED = "actioned", "Listing removed"
        DISMISSED = "dismissed", "Dismissed"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    job = models.ForeignKey("jobs.Job", on_delete=models.CASCADE, related_name="reports")
    reason = models.CharField(max_length=14, choices=Reason.choices)
    details = models.TextField(blank=True, max_length=1000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports_resolved")
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["reporter", "job"], condition=models.Q(status="open"), name="uniq_open_report")
        ]

    def __str__(self) -> str:
        return f"{self.get_reason_display()} — {self.job}"
