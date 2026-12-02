"""Tiny environment helpers: reads a local .env file (never committed) and typed env values."""

import os
from pathlib import Path


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def env_str(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def env_bool(key: str, default: bool = False) -> bool:
    value = os.environ.get(key)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


def env_list(key: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(key, default).split(",") if item.strip()]


def embedded_postgres_url(base_dir: Path) -> str:
    """Start (or reuse) a local PostgreSQL via the pgserver package for development and tests."""
    import pgserver  # dev-only dependency

    _ensure_timezone_data(Path(pgserver.__file__).parent / "pginstall" / "share" / "postgresql")
    server = pgserver.get_server(str(base_dir / ".pgdata"), cleanup_mode=None)
    exists = server.psql("SELECT 1 FROM pg_database WHERE datname = 'skillsync';")
    if "(1 row)" not in exists:
        server.psql("CREATE DATABASE skillsync;")
    return server.get_uri("skillsync")


def _ensure_timezone_data(sharedir: Path) -> None:
    """Some pgserver builds ship without the zoneinfo database; copy it from the tzdata package."""
    target = sharedir / "timezone"
    if (target / "UTC").exists() or not sharedir.exists():
        return
    import shutil

    import tzdata

    source = Path(tzdata.__file__).parent / "zoneinfo"
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__init__.py", "__pycache__", "*.pyc"))
