from django.db import models
from django.utils.text import slugify


def normalise_label(value: str) -> str:
    return " ".join((value or "").split()).strip()


class Skill(models.Model):
    class Source(models.TextChoices):
        CURATED = "curated", "Curated list"
        FEED = "feed", "Job feed tag"
        USER = "user", "Added by a user"

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.CURATED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def resolve(cls, label: str, source: str = Source.USER) -> "Skill | None":
        """Find a skill by case-insensitive name or slug, creating it when it is new."""
        label = normalise_label(label)[:80]
        if not label:
            return None
        slug = slugify(label)[:90] or None
        existing = cls.objects.filter(name__iexact=label).first()
        if existing:
            return existing
        if slug:
            existing = cls.objects.filter(slug=slug).first()
            if existing:
                return existing
        else:
            return None
        skill, _ = cls.objects.get_or_create(slug=slug, defaults={"name": label, "source": source})
        return skill

    @classmethod
    def resolve_many(cls, labels, source: str = Source.USER, limit: int = 30) -> list["Skill"]:
        seen, result = set(), []
        for label in labels:
            skill = cls.resolve(label, source=source)
            if skill and skill.pk not in seen:
                seen.add(skill.pk)
                result.append(skill)
            if len(result) >= limit:
                break
        return result


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return self.name


class Location(models.Model):
    class Kind(models.TextChoices):
        CITY = "city", "City"
        COUNTRY = "country", "Country"
        REMOTE = "remote", "Remote"

    name = models.CharField(max_length=120)
    state = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=80, default="India")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CITY)
    slug = models.SlugField(max_length=140, unique=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["name", "state", "country"], name="uniq_location")]

    def __str__(self) -> str:
        if self.kind == self.Kind.CITY and self.state:
            return f"{self.name}, {self.state}"
        return self.name
