from django.urls import path

from . import views

app_name = "jobs"

urlpatterns = [
    path("", views.job_list, name="list"),
    path("new/", views.job_create, name="create"),
    path("saved/", views.saved_jobs, name="saved"),
    path("company/<slug:slug>/", views.company_detail, name="company"),
    path("<slug:slug>/", views.job_detail, name="detail"),
    path("<slug:slug>/edit/", views.job_edit, name="edit"),
    path("<slug:slug>/toggle-status/", views.job_close, name="toggle_status"),
    path("<slug:slug>/delete/", views.job_delete, name="delete"),
    path("<slug:slug>/save/", views.toggle_save, name="save"),
]
