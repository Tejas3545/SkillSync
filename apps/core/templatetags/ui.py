from django import template
from django.utils.html import format_html

register = template.Library()

STAGE_CLASSES = {
    "applied": "badge--applied",
    "shortlisted": "badge--shortlisted",
    "rejected": "badge--rejected",
    "selected": "badge--selected",
    "withdrawn": "badge--muted",
    "saved": "badge--muted",
    "interview": "badge--review",
    "offer": "badge--selected",
}


@register.simple_tag
def icon(name, size=18, label=""):
    if label:
        return format_html(
            '<svg class="icon" width="{}" height="{}" role="img" aria-label="{}"><use href="#i-{}"></use></svg>',
            size, size, label, name,
        )
    return format_html(
        '<svg class="icon" width="{}" height="{}" aria-hidden="true" focusable="false"><use href="#i-{}"></use></svg>',
        size, size, name,
    )


@register.simple_tag
def stage_badge(stage, label, app_id=None):
    css = STAGE_CLASSES.get(stage, "badge--muted")
    if app_id:
        return format_html(
            '<span class="badge {}" data-stage-badge="{}" data-stage="{}">{}</span>', css, app_id, stage, label
        )
    return format_html('<span class="badge {}" data-stage="{}">{}</span>', css, stage, label)


@register.inclusion_tag("partials/skill_datalist.html")
def skill_datalist():
    from apps.jobs.views import taxonomy_suggestions

    return {"skills": taxonomy_suggestions()}


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Rebuild the current query string with some keys replaced (empty value removes the key)."""
    request = context["request"]
    params = request.GET.copy()
    for key, value in kwargs.items():
        if value in ("", None):
            params.pop(key, None)
        else:
            params[key] = value
    params.pop("page", None) if "page" not in kwargs else None
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


@register.filter
def pct(value, total):
    try:
        return round(100 * int(value) / int(total)) if int(total) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def ago(value):
    """Compact relative time: '3 days ago', 'just now'."""
    from django.utils import timezone
    from django.utils.timesince import timesince

    if not value:
        return ""
    if (timezone.now() - value).total_seconds() < 60:
        return "just now"
    return timesince(value).split(",")[0] + " ago"


@register.simple_tag
def asset(path: str) -> str:
    """Static URL that changes whenever the file changes, so browsers never keep a stale copy.

    In production the manifest storage already puts a content hash in the file name; in
    development a short hash of the file is added as ?v=.
    """
    from django.conf import settings
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    url = static(path)
    if not settings.DEBUG:
        return url
    found = finders.find(path)
    if not found:
        return url
    return f"{url}?v={_file_version(found)}"


def _file_version(file_path: str) -> str:
    import hashlib
    import os

    stat = os.stat(file_path)
    key = (file_path, stat.st_mtime_ns, stat.st_size)
    cached = _VERSIONS.get(key)
    if cached is None:
        with open(file_path, "rb") as fh:
            cached = hashlib.sha256(fh.read()).hexdigest()[:10]
        _VERSIONS[key] = cached
    return cached


_VERSIONS: dict = {}
