from django.core.management.base import BaseCommand

from apps.feeds.importers import IMPORTERS, run_enabled_feeds


class Command(BaseCommand):
    help = "Import real listings from free official job APIs (Himalayas, Remotive)."

    def add_arguments(self, parser):
        parser.add_argument("--source", choices=sorted(IMPORTERS), help="Run only one source.")
        parser.add_argument("--force", action="store_true", help="Ignore the provider's minimum fetch interval.")

    def handle(self, *args, **options):
        if options["source"]:
            runs = [IMPORTERS[options["source"]]().run(force=options["force"])]
        else:
            runs = run_enabled_feeds(force=options["force"])
        for run in runs:
            style = self.style.SUCCESS if run.ok else self.style.ERROR
            self.stdout.write(
                style(f"{run.source}: created {run.created}, updated {run.updated}, closed {run.expired}. {run.error}".strip())
            )
