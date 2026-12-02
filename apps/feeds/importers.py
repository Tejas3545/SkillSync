"""Importers for free, official job APIs. No scraping: each source documents public API access.

Himalayas: https://himalayas.app/api  (credit + link back, keep applicationLink unchanged, drop expired jobs)
Remotive:  https://remotive.com/api/remote-jobs (credit + link back, at most 4 fetches a day, no sign-up wall)
"""

import logging
import re
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import nh3
import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.cache import bump_jobs
from apps.jobs.models import Job
from apps.jobs.search import refresh_search_index
from apps.taxonomy.models import Category, Location, Skill

from .models import FeedRun

log = logging.getLogger(__name__)

EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF️‍⃣]+"
)
ALLOWED_TAGS = {"p", "br", "ul", "ol", "li", "strong", "em", "b", "i", "h3", "h4", "a", "blockquote"}
INDIA_FRIENDLY = re.compile(r"\b(worldwide|anywhere|global|india|asia|apac|emea\s*&\s*apac)\b", re.I)

CATEGORY_HINTS = [
    ("Data Science and Analytics", r"\bdata\b|analytic|business intelligence|\bbi\b"),
    ("Machine Learning", r"machine learning|\bml\b|\bai\b|deep learning|\bnlp\b"),
    ("DevOps and Cloud", r"devops|\bsre\b|cloud|infrastructure|platform engineer"),
    ("Cybersecurity", r"security|cyber|penetration"),
    ("Quality Assurance and Testing", r"\bqa\b|quality assurance|\btest"),
    ("Mobile Development", r"android|\bios\b|mobile|flutter|react native"),
    ("Web Development", r"front[- ]?end|web developer|full[- ]?stack|wordpress"),
    ("Software Engineering", r"software|developer|engineer|programmer|back[- ]?end"),
    ("UI and UX Design", r"\bux\b|\bui\b|product design|user experience|user interface"),
    ("Graphic Design", r"graphic|visual design|illustrat|motion design"),
    ("Product Management", r"product manager|product owner|product management"),
    ("Project Management", r"project manager|program manager|scrum master"),
    ("Marketing", r"marketing|\bseo\b|growth|social media|brand"),
    ("Content Writing", r"writer|writing|content|copy|editor"),
    ("Sales and Business Development", r"\bsales\b|business development|account executive|account manager"),
    ("Customer Support", r"support|customer success|customer service|help ?desk"),
    ("Finance and Accounting", r"financ|account|bookkeep|tax|audit"),
    ("Human Resources", r"\bhr\b|human resources|recruit|talent"),
    ("Operations", r"operations|logistics|supply chain"),
    ("Legal", r"legal|lawyer|counsel|paralegal|compliance"),
    ("Healthcare", r"health|medical|clinical|nurse|physician|therap"),
    ("Education and Training", r"teach|tutor|education|instructor|curriculum"),
    ("Research", r"research"),
]


def clean_text(value: str, limit: int) -> str:
    return " ".join(EMOJI.sub("", value or "").split())[:limit]


def clean_html(html: str) -> str:
    html = EMOJI.sub("", html or "")
    return nh3.clean(html, tags=ALLOWED_TAGS, attributes={"a": {"href"}}, link_rel="noopener noreferrer nofollow")


def guess_category(*texts: str):
    haystack = " ".join(t for t in texts if t).lower()
    for name, pattern in CATEGORY_HINTS:
        if re.search(pattern, haystack):
            return Category.objects.filter(name=name).first()
    return None


# Words too common in ordinary prose to count as evidence of a skill requirement.
PROSE_AMBIGUOUS = {
    "C", "R", "Go", "Swift", "Dart", "Communication", "Teamwork", "Leadership", "Problem Solving",
    "Time Management", "Sales", "Negotiation", "Customer Service", "Statistics", "Accounting", "Recruitment",
}


def _skill_patterns():
    patterns = []
    for skill in Skill.objects.filter(source=Skill.Source.CURATED).only("pk", "name"):
        if skill.name in PROSE_AMBIGUOUS:
            continue
        # Case-sensitive: product and language names are written with capitals ("Python", "SQL").
        patterns.append((skill, re.compile(r"(?<![\w+#.])" + re.escape(skill.name) + r"(?![\w+#])")))
    return patterns


def detect_skills(patterns, *texts: str, limit: int = 12):
    text = " ".join(t for t in texts if t)
    found = []
    for skill, pattern in patterns:
        if pattern.search(text):
            found.append(skill)
            if len(found) >= limit:
                break
    return found


def strip_tags(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html or "")


class BaseImporter:
    source: str = ""
    min_interval = timedelta(hours=0)

    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": settings.FEED_USER_AGENT, "Accept": "application/json"})
        self.patterns = _skill_patterns()
        self.remote = Location.objects.filter(slug="remote").first()

    def too_soon(self) -> bool:
        if not self.min_interval:
            return False
        last = FeedRun.objects.filter(source=self.source, ok=True).first()
        return bool(last and last.started_at > timezone.now() - self.min_interval)

    def fetch(self) -> list[dict]:
        raise NotImplementedError

    def upsert(self, item: dict) -> bool:
        """Create or update one Job from a normalised item. Returns True when created."""
        job = Job.objects.filter(origin=Job.Origin.EXTERNAL, source=self.source, external_id=item["external_id"]).first()
        created = job is None
        if created:
            job = Job(origin=Job.Origin.EXTERNAL, source=self.source, external_id=item["external_id"])
        for field in (
            "title", "company_name", "description", "job_type", "category", "work_mode", "location_text",
            "pay_min", "pay_max", "pay_currency", "pay_period", "apply_url", "source_url", "expires_at", "created_at",
        ):
            if field in item:
                setattr(job, field, item[field])
        job.location = self.remote if job.work_mode == Job.WorkMode.REMOTE else None
        job.status = Job.Status.OPEN
        job.last_seen_at = timezone.now()
        job.experience = item.get("experience", Job.Experience.JUNIOR)
        job.save()
        job.skills.set(item.get("skills", []))
        refresh_search_index(job)
        return created

    def run(self, force: bool = False) -> FeedRun:
        run = FeedRun.objects.create(source=self.source)
        if not force and self.too_soon():
            run.ok, run.error, run.finished_at = True, "Skipped: fetched recently (respecting provider limits).", timezone.now()
            run.save()
            return run
        try:
            items = self.fetch()
            failed = 0
            for item in items:
                try:
                    with transaction.atomic():
                        created = self.upsert(item)
                except Exception:
                    failed += 1
                    log.warning("feed %s: skipped item %s", self.source, item.get("external_id"), exc_info=True)
                    continue
                if created:
                    run.created += 1
                else:
                    run.updated += 1
            run.expired = self.expire()
            run.ok = True
            if failed:
                run.error = f"{failed} listing(s) skipped because of invalid data."
        except Exception as exc:  # network or provider errors are recorded, never raised to users
            log.exception("feed %s failed", self.source)
            run.error = f"{type(exc).__name__}: {exc}"[:2000]
        run.finished_at = timezone.now()
        run.save()
        bump_jobs()
        return run

    def expire(self) -> int:
        now = timezone.now()
        stale = Job.objects.filter(origin=Job.Origin.EXTERNAL, source=self.source, status=Job.Status.OPEN).filter(
            expires_at__lte=now
        )
        count = stale.update(status=Job.Status.CLOSED)
        not_seen = Job.objects.filter(
            origin=Job.Origin.EXTERNAL, source=self.source, status=Job.Status.OPEN, last_seen_at__lt=now - timedelta(days=10)
        )
        return count + not_seen.update(status=Job.Status.CLOSED)


PERIODS = {"hourly": Job.Period.HOUR, "monthly": Job.Period.MONTH, "annual": Job.Period.YEAR, "yearly": Job.Period.YEAR}


def remote_label(regions: list[str]) -> str:
    if not regions:
        return "Remote · Worldwide"
    if len(regions) > 6:
        return "Remote · Open to India and other countries" if "India" in regions else "Remote · Many countries"
    return ("Remote · " + ", ".join(regions))[:200]


def _from_unix(value):
    try:
        return datetime.fromtimestamp(int(value), tz=dt_timezone.utc) if value else None
    except (TypeError, ValueError, OSError):
        return None


class HimalayasImporter(BaseImporter):
    source = Job.Source.HIMALAYAS
    search_url = "https://himalayas.app/jobs/api/search"
    pages = 6
    queries = [{"country": "India"}, {"country": "India", "q": "intern"}]

    def fetch(self) -> list[dict]:
        items, seen = [], set()
        for params in self.queries:
            for page in range(1, self.pages + 1):
                response = self.session.get(self.search_url, params={**params, "page": page}, timeout=20)
                response.raise_for_status()
                jobs = response.json().get("jobs") or []
                for raw in jobs:
                    item = self.normalise(raw)
                    if item and item["external_id"] not in seen:
                        seen.add(item["external_id"])
                        items.append(item)
                if len(jobs) < 20:
                    break
        return items

    def normalise(self, raw: dict) -> dict | None:
        guid = raw.get("guid") or raw.get("applicationLink")
        apply_url = raw.get("applicationLink")
        title = clean_text(raw.get("title"), 160)
        if not guid or not apply_url or not title:
            return None
        expires = _from_unix(raw.get("expiryDate"))
        if expires and expires <= timezone.now():
            return None
        regions = raw.get("locationRestrictions") or []
        employment = (raw.get("employmentType") or "").lower()
        is_intern = "intern" in employment or re.search(r"\bintern(ship)?\b", title, re.I)
        description = clean_html(raw.get("description") or raw.get("excerpt") or "")
        seniority = " ".join(raw.get("seniority") or []).lower()
        experience = Job.Experience.FRESHER if is_intern or "entry" in seniority else (
            Job.Experience.SENIOR if "senior" in seniority or "lead" in seniority else Job.Experience.MID
        )
        pay_min, pay_max = raw.get("minSalary"), raw.get("maxSalary")
        currency = (raw.get("currency") or "")[:3].upper()
        if not currency or not (pay_min or pay_max):
            pay_min = pay_max = None
            currency = "USD"
        if pay_min and pay_max and pay_max < pay_min:
            pay_min, pay_max = pay_max, pay_min
        return {
            "external_id": guid[:255],
            "title": title,
            "company_name": clean_text(raw.get("companyName"), 160) or "Company not listed",
            "description": description,
            "job_type": Job.Type.INTERNSHIP if is_intern else Job.Type.JOB,
            "category": guess_category(title, " ".join(raw.get("parentCategories") or [])),
            "work_mode": Job.WorkMode.REMOTE,
            "location_text": remote_label(regions),
            "pay_min": int(pay_min) if pay_min else None,
            "pay_max": int(pay_max) if pay_max else None,
            "pay_currency": currency,
            "pay_period": PERIODS.get((raw.get("salaryPeriod") or "").lower(), Job.Period.YEAR),
            "apply_url": apply_url[:600],
            "source_url": guid[:600],
            "expires_at": expires,
            "created_at": _from_unix(raw.get("pubDate")) or timezone.now(),
            "experience": experience,
            "skills": detect_skills(self.patterns, title, strip_tags(description)),
        }


class RemotiveImporter(BaseImporter):
    source = Job.Source.REMOTIVE
    url = "https://remotive.com/api/remote-jobs"
    min_interval = timedelta(hours=6)  # Remotive asks for at most four fetches a day

    def fetch(self) -> list[dict]:
        response = self.session.get(self.url, timeout=30)
        response.raise_for_status()
        items = []
        for raw in response.json().get("jobs") or []:
            item = self.normalise(raw)
            if item:
                items.append(item)
        return items

    def normalise(self, raw: dict) -> dict | None:
        location = raw.get("candidate_required_location") or ""
        if location and not INDIA_FRIENDLY.search(location):
            return None
        url, title = raw.get("url"), clean_text(raw.get("title"), 160)
        if not raw.get("id") or not url or not title:
            return None
        description = clean_html(raw.get("description") or "")
        job_type = (raw.get("job_type") or "").lower()
        is_intern = "intern" in job_type or re.search(r"\bintern(ship)?\b", title, re.I)
        try:
            published = datetime.fromisoformat(raw.get("publication_date")).replace(tzinfo=dt_timezone.utc)
        except (TypeError, ValueError):
            published = timezone.now()
        tags = [t for t in (raw.get("tags") or []) if isinstance(t, str)]
        tag_skills = [s for s in (Skill.objects.filter(name__iexact=t.strip()).first() for t in tags[:25]) if s]
        detected = detect_skills(self.patterns, title, strip_tags(description))
        skills = list({s.pk: s for s in tag_skills + detected}.values())[:12]
        return {
            "external_id": str(raw["id"]),
            "title": title,
            "company_name": clean_text(raw.get("company_name"), 160) or "Company not listed",
            "description": description,
            "job_type": Job.Type.INTERNSHIP if is_intern else Job.Type.JOB,
            "category": guess_category(title, raw.get("category") or ""),
            "work_mode": Job.WorkMode.REMOTE,
            "location_text": f"Remote · {location or 'Worldwide'}"[:200],
            "apply_url": url[:600],
            "source_url": url[:600],
            "expires_at": published + timedelta(days=45),
            "created_at": published,
            "experience": Job.Experience.FRESHER if is_intern else Job.Experience.MID,
            "skills": skills,
        }


IMPORTERS = {cls.source: cls for cls in (HimalayasImporter, RemotiveImporter)}


def run_enabled_feeds(force: bool = False) -> list[FeedRun]:
    runs = []
    for name in settings.FEEDS_ENABLED:
        importer = IMPORTERS.get(name)
        if importer:
            runs.append(importer().run(force=force))
    return runs
