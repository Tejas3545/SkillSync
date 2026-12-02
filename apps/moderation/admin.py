from django.contrib import admin

from .models import Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ["job", "reason", "status", "reporter", "created_at"]
    list_filter = ["status", "reason"]
