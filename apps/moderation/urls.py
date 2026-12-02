from django.urls import path

from . import views

app_name = "moderation"

urlpatterns = [path("job/<slug:slug>/", views.report_job, name="report_job")]
