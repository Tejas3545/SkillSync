from importlib import import_module

from django.apps import AppConfig


class JobsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.jobs"
    label = "jobs"
    verbose_name = "Jobs"

    def ready(self):
        # Importing the module connects its signal receivers (cache invalidation on job changes).
        import_module(f"{self.name}.signals")
