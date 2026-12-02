from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Company, EducationEntry, RecruiterProfile, Resume, ResumeAccessLog, StudentProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-date_joined"]
    list_display = ["email", "full_name", "role", "is_active", "date_joined"]
    list_filter = ["role", "is_active", "is_staff"]
    search_fields = ["email", "full_name", "username"]
    fieldsets = (
        (None, {"fields": ("email", "username", "password")}),
        ("Profile", {"fields": ("full_name", "role", "is_adult", "accepted_terms_at")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "username", "role", "password1", "password2")}),)
    actions = ["deactivate", "activate"]

    @admin.action(description="Deactivate selected users")
    def deactivate(self, request, queryset):
        queryset.exclude(pk=request.user.pk).update(is_active=False)

    @admin.action(description="Activate selected users")
    def activate(self, request, queryset):
        queryset.update(is_active=True)


class EducationInline(admin.TabularInline):
    model = EducationEntry
    extra = 0


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "headline", "location", "visibility", "updated_at"]
    search_fields = ["user__email", "user__full_name", "headline"]
    autocomplete_fields = ["skills"]
    inlines = [EducationInline]


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ["original_name", "profile", "size", "is_primary", "uploaded_at"]
    exclude = ["content"]
    readonly_fields = ["sha256", "size"]

    def get_queryset(self, request):
        return super().get_queryset(request).defer("content")


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ["name", "website", "is_verified", "created_at"]
    list_filter = ["is_verified"]
    search_fields = ["name", "website"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(RecruiterProfile)
class RecruiterProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "company", "title"]
    search_fields = ["user__email", "company__name"]


@admin.register(ResumeAccessLog)
class ResumeAccessLogAdmin(admin.ModelAdmin):
    list_display = ["resume", "viewer", "viewed_at"]
