from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.text import slugify


class JobQuerySet(models.QuerySet):
    def visible(self):
        now = timezone.now()
        return self.filter(status=Job.Status.OPEN).filter(
            models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
        ).filter(models.Q(apply_deadline__isnull=True) | models.Q(apply_deadline__gte=timezone.localdate()))

    def native(self):
        return self.filter(origin=Job.Origin.NATIVE)

    def external(self):
        return self.filter(origin=Job.Origin.EXTERNAL)

    def for_listing(self):
        return self.select_related("company", "category", "location").prefetch_related("skills")


class Job(models.Model):
    class Origin(models.TextChoices):
        NATIVE = "native", "Posted on SkillSync"
        EXTERNAL = "external", "Partner board"

    class Type(models.TextChoices):
        JOB = "job", "Job"
        INTERNSHIP = "internship", "Internship"

    class WorkMode(models.TextChoices):
        ONSITE = "onsite", "On-site"
        HYBRID = "hybrid", "Hybrid"
        REMOTE = "remote", "Remote"

    class Experience(models.TextChoices):
        FRESHER = "fresher", "Fresher"
        JUNIOR = "junior", "0-2 years"
        MID = "mid", "2-5 years"
        SENIOR = "senior", "5+ years"

    class Period(models.TextChoices):
        HOUR = "hour", "per hour"
        MONTH = "month", "per month"
        YEAR = "year", "per year"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"
        REMOVED = "removed", "Removed by moderators"

    class Source(models.TextChoices):
        HIMALAYAS = "himalayas", "Himalayas"
        REMOTIVE = "remotive", "Remotive"
        ADZUNA = "adzuna", "Adzuna"

    origin = models.CharField(max_length=10, choices=Origin.choices, default=Origin.NATIVE)
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=190, unique=True)
    company = models.ForeignKey("accounts.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="jobs")
    company_name = models.CharField(max_length=160)
    description = models.TextField(help_text="Plain text for native posts; sanitised HTML for partner listings.")
    job_type = models.CharField(max_length=12, choices=Type.choices, default=Type.INTERNSHIP)
    category = models.ForeignKey("taxonomy.Category", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    work_mode = models.CharField(max_length=8, choices=WorkMode.choices, default=WorkMode.ONSITE)
    location = models.ForeignKey("taxonomy.Location", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    location_text = models.CharField(max_length=200, blank=True)
    skills = models.ManyToManyField("taxonomy.Skill", blank=True, related_name="jobs")
    skills_text = models.TextField(blank=True, editable=False)
    experience = models.CharField(max_length=8, choices=Experience.choices, default=Experience.FRESHER)
    pay_min = models.PositiveIntegerField(null=True, blank=True)
    pay_max = models.PositiveIntegerField(null=True, blank=True)
    pay_currency = models.CharField(max_length=3, default="INR")
    pay_period = models.CharField(max_length=5, choices=Period.choices, default=Period.MONTH)
    is_unpaid = models.BooleanField(default=False)
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True)
    openings = models.PositiveSmallIntegerField(default=1)
    apply_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs_posted")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    # Partner listings (official APIs only)
    source = models.CharField(max_length=12, choices=Source.choices, blank=True)
    external_id = models.CharField(max_length=255, blank=True)
    apply_url = models.URLField(max_length=600, blank=True)
    source_url = models.URLField(max_length=600, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    search_vector = SearchVectorField(null=True, editable=False)

    objects = JobQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "origin", "-created_at"], name="job_status_origin_created"),
            models.Index(fields=["job_type", "status"], name="job_type_status"),
            models.Index(fields=["apply_deadline"], name="job_deadline"),
            GinIndex(fields=["search_vector"], name="job_search_vector"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"],
                condition=models.Q(origin="external"),
                name="uniq_external_job",
            ),
            models.CheckConstraint(
                condition=models.Q(pay_min__isnull=True) | models.Q(pay_max__isnull=True) | models.Q(pay_max__gte=models.F("pay_min")),
                name="job_pay_range_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} at {self.company_name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.title}-{self.company_name}")[:170] or "job"
            self.slug = f"{base}-{get_random_string(6).lower()}"
        if self.company_id and not self.company_name:
            self.company_name = self.company.name
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("jobs:detail", args=[self.slug])

    @property
    def is_native(self) -> bool:
        return self.origin == self.Origin.NATIVE

    @property
    def is_external(self) -> bool:
        return self.origin == self.Origin.EXTERNAL

    @property
    def is_accepting(self) -> bool:
        if self.status != self.Status.OPEN:
            return False
        if self.apply_deadline and self.apply_deadline < timezone.localdate():
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True

    @property
    def place(self) -> str:
        if self.work_mode == self.WorkMode.REMOTE and not self.location_id:
            return self.location_text or "Remote"
        return str(self.location) if self.location_id else (self.location_text or "Location not specified")

    @property
    def pay_label(self) -> str:
        if self.is_unpaid:
            return "Unpaid"
        if not self.pay_min and not self.pay_max:
            return ""
        symbol = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(self.pay_currency, self.pay_currency + " ")

        def fmt(n: int) -> str:
            if self.pay_currency == "INR" and n >= 100000:
                return f"{n / 100000:.1f}".rstrip("0").rstrip(".") + "L"
            if n >= 1000:
                return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "k"
            return str(n)

        if self.pay_min and self.pay_max and self.pay_min != self.pay_max:
            amount = f"{symbol}{fmt(self.pay_min)}–{fmt(self.pay_max)}"
        else:
            amount = f"{symbol}{fmt(self.pay_max or self.pay_min)}"
        return f"{amount} {self.get_pay_period_display()}"

    @property
    def company_monogram(self) -> str:
        words = [w for w in self.company_name.split() if w[:1].isalnum()]
        return "".join(w[0] for w in words[:2]).upper() or "?"

    @property
    def days_left(self):
        if not self.apply_deadline:
            return None
        return (self.apply_deadline - timezone.localdate()).days


class SavedJob(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_jobs")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="saved_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "job"], name="uniq_saved_job")]
