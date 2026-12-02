from django.urls import path

from . import views

app_name = "feeds"

urlpatterns = [
    path("cron/import-jobs/", views.cron_import, name="cron_import"),
]
