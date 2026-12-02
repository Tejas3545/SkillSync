from django.urls import path

from . import views

app_name = "console"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("users/", views.users, name="users"),
    path("users/<int:pk>/toggle/", views.user_toggle, name="user_toggle"),
    path("companies/", views.companies, name="companies"),
    path("companies/<int:pk>/verify/", views.company_verify, name="company_verify"),
    path("jobs/", views.jobs, name="jobs"),
    path("jobs/<int:pk>/moderate/", views.job_moderate, name="job_moderate"),
    path("reports/", views.reports, name="reports"),
    path("reports/<int:pk>/resolve/", views.report_resolve, name="report_resolve"),
    path("feeds/", views.feeds, name="feeds"),
    path("feeds/run/", views.feeds_run, name="feeds_run"),
]
