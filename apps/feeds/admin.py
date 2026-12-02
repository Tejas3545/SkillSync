from django.contrib import admin

from .models import FeedRun


@admin.register(FeedRun)
class FeedRunAdmin(admin.ModelAdmin):
    list_display = ["source", "started_at", "ok", "created", "updated", "expired"]
    list_filter = ["source", "ok"]
