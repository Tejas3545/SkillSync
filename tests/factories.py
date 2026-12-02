"""Test-only helpers. Fake data exists only inside the test database, never in the product."""

from django.utils import timezone

from apps.accounts.models import Company, RecruiterProfile, Resume, StudentProfile, User, resume_sha
from apps.jobs.models import Job
from apps.jobs.search import refresh_search_index
from apps.taxonomy.models import Category, Location, Skill

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PASSWORD = "Str0ng-test-pass!"


def make_student(email="student@test.example", skills=()):
    user = User.objects.create_user(email=email, password=PASSWORD, full_name="Test Student", role=User.Role.STUDENT, is_adult=True)
    profile = StudentProfile.objects.create(user=user)
    if skills:
        profile.skills.set(Skill.resolve_many(skills))
    return user


def add_resume(user, name="cv.pdf"):
    return Resume.objects.create(
        profile=user.student_profile, original_name=name, content=PDF, size=len(PDF), sha256=resume_sha(PDF), is_primary=True
    )


def make_recruiter(email="hr@acme.test", company_name="Acme Test Co", website="https://acme.test"):
    user = User.objects.create_user(email=email, password=PASSWORD, full_name="Test Recruiter", role=User.Role.RECRUITER, is_adult=True)
    company = Company.objects.create(name=company_name, website=website)
    profile = RecruiterProfile.objects.create(user=user, company=company)
    profile.refresh_verification()
    return user


def make_admin(email="admin@test.example"):
    return User.objects.create_superuser(email=email, password=PASSWORD)


def make_job(recruiter, title="Backend Intern", skills=("Python", "SQL"), **extra):
    company = recruiter.recruiter_profile.company
    location, _ = Location.objects.get_or_create(slug="pune-maharashtra", defaults={"name": "Pune", "state": "Maharashtra"})
    category, _ = Category.objects.get_or_create(slug="software-engineering", defaults={"name": "Software Engineering"})
    data = dict(
        origin=Job.Origin.NATIVE,
        title=title,
        company=company,
        company_name=company.name,
        description="Build and test REST endpoints with the backend team. " * 3,
        job_type=Job.Type.INTERNSHIP,
        category=category,
        work_mode=Job.WorkMode.ONSITE,
        location=location,
        pay_min=10000,
        pay_max=15000,
        duration_months=3,
        posted_by=recruiter,
        status=Job.Status.OPEN,
        created_at=timezone.now(),
    )
    data.update(extra)
    job = Job.objects.create(**data)
    job.skills.set(Skill.resolve_many(skills))
    refresh_search_index(job)
    return job
