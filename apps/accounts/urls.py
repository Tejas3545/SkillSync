from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("password/reset/", views.PasswordResetView.as_view(), name="password_reset"),
    path(
        "password/reset/sent/",
        auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path("password/reset/<uidb64>/<token>/", views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path(
        "password/reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path("profile/", views.profile, name="profile"),
    path("profile/education/add/", views.education_add, name="education_add"),
    path("profile/education/<int:pk>/delete/", views.education_delete, name="education_delete"),
    path("profile/resumes/upload/", views.resume_upload, name="resume_upload"),
    path("profile/resumes/<int:pk>/primary/", views.resume_primary, name="resume_primary"),
    path("profile/resumes/<int:pk>/delete/", views.resume_delete, name="resume_delete"),
    path("resumes/<int:pk>/", views.resume_view, name="resume"),
    path("company/", views.company, name="company"),
    path("settings/", views.account, name="account"),
    path("settings/export/", views.export_data, name="export"),
]
