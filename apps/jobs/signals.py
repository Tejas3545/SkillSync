from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from apps.core.cache import bump_jobs

from .models import Job


@receiver(post_save, sender=Job)
def job_saved(sender, instance, **kwargs):
    bump_jobs()


@receiver(post_delete, sender=Job)
def job_deleted(sender, instance, **kwargs):
    bump_jobs()


@receiver(m2m_changed, sender=Job.skills.through)
def job_skills_changed(sender, instance, action, **kwargs):
    if action in {"post_add", "post_remove", "post_clear"} and isinstance(instance, Job):
        bump_jobs()
