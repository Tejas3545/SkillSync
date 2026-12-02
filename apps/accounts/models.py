import hashlib
from urllib.parse import urlparse

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class SkillSyncUserManager(UserManager):
    """Email is the login; the username is generated when it is not given."""

    def _unique_username(self, email: str) -> str:
        base = slugify((email or "user").split("@")[0])[:24] or "user"
        candidate, n = base, 1
        while self.model.objects.filter(username=candidate).exists():
            n += 1
            candidate = f"{base}{n}"
        return candidate

    def create_user(self, email=None, password=None, username=None, **extra_fields):
        email = self.normalize_email(email)
        username = username or self._unique_username(email)
        return super().create_user(username=username, email=email, password=password, **extra_fields)

    def create_superuser(self, email=None, password=None, username=None, **extra_fields):
        email = self.normalize_email(email)
        username = username or self._unique_username(email)
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("is_adult", True)
        return super().create_superuser(username=username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        RECRUITER = "recruiter", "Recruiter"
        ADMIN = "admin", "Admin"

    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=120, blank=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT)
    is_adult = models.BooleanField(default=False, help_text="Confirmed 18 or older at sign-up.")
    accepted_terms_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    objects = SkillSyncUserManager()

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self) -> str:
        return self.display_name

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
            self.is_staff = True
        if self.role == self.Role.ADMIN:
            self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def display_name(self) -> str:
        return self.full_name or self.email.split("@")[0]

    @property
    def initials(self) -> str:
        parts = self.display_name.replace(".", " ").split()
        return "".join(p[0] for p in parts[:2]).upper() or "U"

    @property
    def is_student(self) -> bool:
        return self.role == self.Role.STUDENT

    @property
    def is_recruiter(self) -> bool:
        return self.role == self.Role.RECRUITER

    @property
    def is_site_admin(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser


class Company(models.Model):
    class Size(models.TextChoices):
        S1 = "1-10", "1-10 people"
        S2 = "11-50", "11-50 people"
        S3 = "51-200", "51-200 people"
        S4 = "201-1000", "201-1000 people"
        S5 = "1000+", "1000+ people"

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    website = models.URLField(blank=True)
    industry = models.CharField(max_length=80, blank=True)
    size = models.CharField(max_length=10, choices=Size.choices, blank=True)
    location = models.ForeignKey("taxonomy.Location", null=True, blank=True, on_delete=models.SET_NULL)
    about = models.TextField(blank=True, max_length=3000)
    is_verified = models.BooleanField(default=False, help_text="Recruiter email domain matches the website.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "companies"

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:120] or "company"
            slug, n = base, 1
            while Company.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("jobs:company", args=[self.slug])

    @property
    def domain(self) -> str:
        host = urlparse(self.website).netloc.lower() if self.website else ""
        return host[4:] if host.startswith("www.") else host

    @property
    def monogram(self) -> str:
        words = [w for w in self.name.split() if w[:1].isalnum()]
        return "".join(w[0] for w in words[:2]).upper() or self.name[:1].upper()


FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.in", "outlook.com", "hotmail.com", "live.com", "icloud.com",
    "proton.me", "protonmail.com", "rediffmail.com", "aol.com", "zoho.com", "gmx.com", "yandex.com",
}


def email_matches_domain(email: str, domain: str) -> bool:
    if not email or not domain or "@" not in email:
        return False
    email_domain = email.rsplit("@", 1)[1].lower()
    if email_domain in FREE_MAIL_DOMAINS:
        return False
    return email_domain == domain or email_domain.endswith("." + domain)


class RecruiterProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="recruiter_profile")
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="recruiters")
    title = models.CharField("your role", max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)

    def __str__(self) -> str:
        return f"{self.user} at {self.company}"

    def refresh_verification(self) -> None:
        verified = email_matches_domain(self.user.email, self.company.domain)
        if verified and not self.company.is_verified:
            self.company.is_verified = True
            self.company.save(update_fields=["is_verified"])


class StudentProfile(models.Model):
    class Visibility(models.TextChoices):
        APPLIED = "applied", "Only recruiters I apply to"
        RECRUITERS = "recruiters", "Any verified recruiter"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    headline = models.CharField(max_length=120, blank=True, help_text="For example: Final-year B.Tech, Computer Science")
    about = models.TextField(blank=True, max_length=2000)
    phone = models.CharField(max_length=20, blank=True)
    location = models.ForeignKey("taxonomy.Location", null=True, blank=True, on_delete=models.SET_NULL)
    portfolio_url = models.URLField(blank=True)
    skills = models.ManyToManyField("taxonomy.Skill", blank=True, related_name="students")
    visibility = models.CharField(max_length=12, choices=Visibility.choices, default=Visibility.APPLIED)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile of {self.user}"

    @property
    def primary_resume(self):
        resumes = self.resumes.defer("content")
        return resumes.filter(is_primary=True).first() or resumes.first()

    def completeness(self) -> int:
        checks = [
            bool(self.user.full_name),
            bool(self.headline),
            bool(self.phone),
            bool(self.location_id),
            self.skills.exists(),
            self.education.exists(),
            self.resumes.exists(),
        ]
        return round(100 * sum(checks) / len(checks))


class EducationEntry(models.Model):
    profile = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="education")
    institution = models.CharField(max_length=160)
    degree = models.CharField(max_length=120, help_text="For example: B.Tech, BCA, M.Sc, Class XII")
    field_of_study = models.CharField(max_length=120, blank=True)
    start_year = models.PositiveSmallIntegerField()
    end_year = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Leave empty if ongoing")
    grade = models.CharField(max_length=30, blank=True, help_text="CGPA or percentage")

    class Meta:
        ordering = ["-start_year"]
        verbose_name_plural = "education entries"

    def __str__(self) -> str:
        return f"{self.degree}, {self.institution}"


def resume_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Resume(models.Model):
    """Resume PDFs live in PostgreSQL, so there is no public file URL to guess."""

    profile = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="resumes")
    original_name = models.CharField(max_length=160)
    content = models.BinaryField()
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    is_primary = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-is_primary", "-uploaded_at"]

    def __str__(self) -> str:
        return self.original_name

    def get_absolute_url(self) -> str:
        return reverse("accounts:resume", args=[self.pk])


class ResumeAccessLog(models.Model):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="access_log")
    viewer = models.ForeignKey(User, on_delete=models.CASCADE)
    viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-viewed_at"]
