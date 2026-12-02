from django.conf import settings
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "SkillSync Backstage"
admin.site.site_title = "SkillSync Backstage"
admin.site.index_title = "Data management"

urlpatterns = [
    path("", include("apps.core.urls")),
    path("account/", include("apps.accounts.urls")),
    path("jobs/", include("apps.jobs.urls")),
    path("applications/", include("apps.applications.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("reports/", include("apps.moderation.urls")),
    path("console/", include("apps.console.urls")),
    path("internal/", include("apps.feeds.urls")),
    path("api/", include("apps.api.urls")),
    path(settings.ADMIN_URL, admin.site.urls),
]

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"
