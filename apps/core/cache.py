"""Versioned cache helpers. Reads and writes fail soft, so a cache outage only costs speed."""

import hashlib
import json
import logging

from django.core.cache import cache
from django.db import transaction

log = logging.getLogger(__name__)

JOBS_VERSION_KEY = "jobs:version"
TAXONOMY_VERSION_KEY = "taxonomy:version"


def _get_version(key: str) -> int:
    try:
        version = cache.get(key)
        if version is None:
            cache.add(key, 1, timeout=None)
            version = cache.get(key) or 1
        return int(version)
    except Exception:  # pragma: no cover - depends on cache backend health
        log.warning("cache unavailable while reading %s", key, exc_info=True)
        return 0


def bump(key: str) -> None:
    def _bump():
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 2, timeout=None)
        except Exception:  # pragma: no cover
            log.warning("cache unavailable while bumping %s", key, exc_info=True)

    transaction.on_commit(_bump)


def bump_jobs() -> None:
    bump(JOBS_VERSION_KEY)


def bump_taxonomy() -> None:
    bump(TAXONOMY_VERSION_KEY)


def make_key(prefix: str, version_key: str, params=None) -> str:
    digest = hashlib.md5(json.dumps(params or {}, sort_keys=True, default=str).encode()).hexdigest()
    return f"{prefix}:v{_get_version(version_key)}:{digest}"


def cached(key: str, producer, timeout: int = 300):
    try:
        value = cache.get(key)
    except Exception:  # pragma: no cover
        value = None
    if value is not None:
        return value
    value = producer()
    try:
        cache.set(key, value, timeout)
    except Exception:  # pragma: no cover
        log.warning("cache unavailable while writing %s", key, exc_info=True)
    return value
