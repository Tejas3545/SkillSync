from django.contrib import admin

from .models import Category, Location, Skill


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "source"]
    list_filter = ["source"]
    search_fields = ["name"]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug"]
    search_fields = ["name"]


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ["name", "state", "country", "kind"]
    list_filter = ["kind", "state"]
    search_fields = ["name", "state"]
