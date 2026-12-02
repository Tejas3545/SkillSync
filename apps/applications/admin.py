from django.contrib import admin

from .models import Application, ApplicationEvent, TrackedApplication


class EventInline(admin.TabularInline):
    model = ApplicationEvent
    extra = 0
    readonly_fields = ["from_stage", "to_stage", "actor", "note", "created_at"]


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ["student", "job", "stage", "created_at"]
    list_filter = ["stage"]
    search_fields = ["student__email", "job__title"]
    raw_id_fields = ["student", "job", "resume"]
    inlines = [EventInline]


admin.site.register(TrackedApplication)
