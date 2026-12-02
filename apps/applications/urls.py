from django.urls import path

from . import views

app_name = "applications"

urlpatterns = [
    path("student/", views.student_dashboard, name="student_dashboard"),
    path("mine/", views.my_applications, name="mine"),
    path("apply/<slug:slug>/", views.apply, name="apply"),
    path("<int:pk>/withdraw/", views.withdraw_view, name="withdraw"),
    path("tracked/add/", views.tracked_add, name="tracked_add"),
    path("tracked/<int:pk>/update/", views.tracked_update, name="tracked_update"),
    path("tracked/<int:pk>/delete/", views.tracked_delete, name="tracked_delete"),
    path("deadlines.ics", views.deadlines_ics, name="deadlines_ics"),
    path("recruiter/", views.recruiter_dashboard, name="recruiter_dashboard"),
    path("pipeline/<slug:slug>/", views.pipeline, name="pipeline"),
    path("candidate/<int:pk>/", views.candidate, name="candidate"),
    path("candidate/<int:pk>/stage/", views.set_stage, name="set_stage"),
]
