import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from apps.taxonomy.models import Category, Location, Skill

DATA = Path(__file__).resolve().parents[2] / "data" / "taxonomy.json"


class Command(BaseCommand):
    help = "Load reference data (skills, categories, Indian cities). Safe to run repeatedly."

    @transaction.atomic
    def handle(self, *args, **options):
        data = json.loads(DATA.read_text(encoding="utf-8"))
        made = {"skills": 0, "categories": 0, "locations": 0}
        for name in data["categories"]:
            _, created = Category.objects.get_or_create(slug=slugify(name), defaults={"name": name})
            made["categories"] += created
        for name in data["skills"]:
            if Skill.objects.filter(name__iexact=name).exists():
                continue
            slug = slugify(name) or slugify(name.replace("#", "sharp").replace("+", "plus"))
            if name == "C++":
                slug = "cpp"
            elif name == "C#":
                slug = "csharp"
            elif name == ".NET":
                slug = "dotnet"
            _, created = Skill.objects.get_or_create(slug=slug, defaults={"name": name, "source": Skill.Source.CURATED})
            made["skills"] += created
        remote, created = Location.objects.get_or_create(
            slug="remote", defaults={"name": "Remote", "country": "", "kind": Location.Kind.REMOTE}
        )
        made["locations"] += created
        for city, state in data["cities"]:
            _, created = Location.objects.get_or_create(
                slug=slugify(f"{city}-{state}"),
                defaults={"name": city, "state": state, "country": "India", "kind": Location.Kind.CITY},
            )
            made["locations"] += created
        self.stdout.write(self.style.SUCCESS(f"Reference data ready: {made}"))
