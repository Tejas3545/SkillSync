"""Resume rules shared by the web pages and the REST API."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Resume, resume_sha

MAX_RESUMES = 5


def check_pdf(upload) -> None:
    if upload.size > settings.RESUME_MAX_BYTES:
        raise ValidationError("The file is larger than 5 MB.")
    if not upload.name.lower().endswith(".pdf"):
        raise ValidationError("Upload a PDF file.")
    head = upload.read(5)
    upload.seek(0)
    if head != b"%PDF-":
        raise ValidationError("This file is not a valid PDF.")


def save_resume(profile, upload) -> Resume:
    """Validate and store a PDF resume. The first resume becomes the primary one."""
    check_pdf(upload)
    if profile.resumes.count() >= MAX_RESUMES:
        raise ValidationError(f"You can keep up to {MAX_RESUMES} resumes. Delete an old one first.")
    data = upload.read()
    with transaction.atomic():
        return Resume.objects.create(
            profile=profile,
            original_name=upload.name[-160:],
            content=data,
            size=len(data),
            sha256=resume_sha(data),
            is_primary=not profile.resumes.exists(),
        )


def delete_resume(resume) -> None:
    """Delete a resume; if it was the primary one, the newest remaining resume takes over."""
    profile = resume.profile
    with transaction.atomic():
        was_primary = resume.is_primary
        resume.delete()
        if was_primary:
            nxt = profile.resumes.defer("content").order_by("-uploaded_at").first()
            if nxt:
                nxt.is_primary = True
                nxt.save(update_fields=["is_primary"])
