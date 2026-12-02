from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("jobs", views.JobViewSet, basename="job")
router.register("applications", views.ApplicationViewSet, basename="application")
router.register("notifications", views.NotificationViewSet, basename="notification")
router.register("me/education", views.EducationViewSet, basename="education")
router.register("me/resumes", views.ResumeViewSet, basename="resume")
router.register("saved-jobs", views.SavedJobViewSet, basename="saved-job")

urlpatterns = [
    path("v1/auth/token/", views.ThrottledTokenView.as_view(), name="token"),
    path("v1/auth/token/refresh/", views.ThrottledRefreshView.as_view(), name="token_refresh"),
    path("v1/auth/register/", views.RegisterView.as_view(), name="api_register"),
    path("v1/me/", views.MeView.as_view(), name="me"),
    path("v1/me/profile/", views.StudentProfileView.as_view(), name="student_profile"),
    path("v1/skills/", views.SkillList.as_view(), name="skills"),
    path("v1/categories/", views.CategoryList.as_view(), name="categories"),
    path("v1/locations/", views.LocationList.as_view(), name="locations"),
    path("v1/", include(router.urls)),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
