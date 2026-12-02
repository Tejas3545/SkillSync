"""PostgreSQL full-text search, plus trigram similarity for typos when pg_trgm is installed."""

from functools import lru_cache

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector, TrigramSimilarity
from django.db import connection
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce, Greatest

from .models import Job

VECTOR = (
    SearchVector("title", weight="A", config="english")
    + SearchVector("skills_text", weight="A", config="english")
    + SearchVector("company_name", weight="B", config="english")
    + SearchVector("location_text", weight="B", config="english")
    + SearchVector("description", weight="C", config="english")
)


@lru_cache(maxsize=1)
def trigram_available() -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")
        return cursor.fetchone() is not None


def refresh_search_index(job: Job) -> None:
    """Copy M2M skills into a text column and rebuild the stored search vector."""
    skills_text = " ".join(job.skills.values_list("name", flat=True))
    place = str(job.location) if job.location_id else ""
    location_text = job.location_text or place
    Job.objects.filter(pk=job.pk).update(skills_text=skills_text, location_text=location_text)
    Job.objects.filter(pk=job.pk).update(search_vector=VECTOR)
    job.skills_text = skills_text
    job.location_text = location_text


def search_jobs(queryset, text: str):
    text = (text or "").strip()[:100]
    if not text:
        return queryset
    query = SearchQuery(text, search_type="websearch", config="english")
    match = Q(search_vector=query) | Q(title__icontains=text) | Q(company_name__icontains=text)
    queryset = queryset.annotate(rank=Coalesce(SearchRank(F("search_vector"), query), Value(0.0)))
    order = ["-rank"]
    if trigram_available():
        queryset = queryset.annotate(
            similarity=Greatest(TrigramSimilarity("title", text), TrigramSimilarity("company_name", text))
        )
        match |= Q(similarity__gt=0.3)
        order.append("-similarity")
    return queryset.filter(match).order_by(*order, "-created_at")
