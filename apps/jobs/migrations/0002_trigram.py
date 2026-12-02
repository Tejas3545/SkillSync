"""Enable pg_trgm (typo-tolerant search) when the PostgreSQL server provides it.

Managed hosts such as Neon and Supabase ship it; minimal local builds may not, and search then
falls back to full-text matching only.
"""

from django.db import migrations


def enable_trigram(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")
        if cursor.fetchone() is None:
            return
        cursor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS job_title_trgm ON jobs_job USING gin (title gin_trgm_ops)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS job_company_trgm ON jobs_job USING gin (company_name gin_trgm_ops)"
        )


def disable_trigram(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("DROP INDEX IF EXISTS job_title_trgm")
        cursor.execute("DROP INDEX IF EXISTS job_company_trgm")


class Migration(migrations.Migration):
    dependencies = [("jobs", "0001_initial")]

    operations = [migrations.RunPython(enable_trigram, disable_trigram)]
