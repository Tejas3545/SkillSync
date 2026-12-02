from django.contrib import admin

from .models import Job, SavedJob


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["title", "company_name", "origin", "job_type", "status", "created_at"]
    list_filter = ["origin", "status", "job_type", "work_mode", "source"]
    search_fields = ["title", "company_name"]
    autocomplete_fields = ["skills"]
    readonly_fields = ["slug", "skills_text", "external_id", "last_seen_at"]
    exclude = ["search_vector"]
    actions = ["remove", "restore"]

    @admin.action(description="Remove selected listings (moderation)")
    def remove(self, request, queryset):
        for job in queryset:
            job.status = Job.Status.REMOVED
            job.save(update_fields=["status", "updated_at"])

    @admin.action(description="Restore selected listings")
    def restore(self, request, queryset):
        for job in queryset:
            job.status = Job.Status.OPEN
            job.save(update_fields=["status", "updated_at"])


admin.site.register(SavedJob)
