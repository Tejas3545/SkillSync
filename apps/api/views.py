from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.accounts.models import EducationEntry, Resume, StudentProfile
from apps.accounts.services import delete_resume, save_resume
from apps.applications.models import Application
from apps.applications.services import ApplicationError, apply_to_job, change_stage, withdraw
from apps.core.cache import TAXONOMY_VERSION_KEY, cached, make_key
from apps.jobs.models import Job, SavedJob
from apps.jobs.views import _filters_from, filtered_jobs
from apps.notifications.models import Notification
from apps.taxonomy.models import Category, Location, Skill

from . import serializers as s
from .permissions import IsRecruiter, IsStudent


class ThrottledTokenView(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class ThrottledRefreshView(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class RegisterView(generics.CreateAPIView):
    serializer_class = s.RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(s.MeSerializer(user).data, status=status.HTTP_201_CREATED)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = s.MeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


@extend_schema(
    parameters=[
        OpenApiParameter("q", str, description="Full-text search across title, skills, company and description"),
        OpenApiParameter("type", str, enum=Job.Type.values),
        OpenApiParameter("mode", str, enum=Job.WorkMode.values),
        OpenApiParameter("category", str, description="Category slug"),
        OpenApiParameter("location", str, description="Location slug"),
        OpenApiParameter("skill", str, description="Skill slug"),
        OpenApiParameter("origin", str, enum=Job.Origin.values),
        OpenApiParameter("paid", str, enum=["1"]),
        OpenApiParameter("sort", str, enum=["relevance", "newest", "deadline", "pay"]),
    ]
)
class JobViewSet(viewsets.ModelViewSet):
    serializer_class = s.JobSerializer
    filter_backends = []
    lookup_field = "pk"

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.AllowAny()]
        if self.action == "mine":
            return [permissions.IsAuthenticated(), IsRecruiter()]
        if self.action == "apply":
            return [permissions.IsAuthenticated(), IsStudent()]
        return [permissions.IsAuthenticated(), IsRecruiter()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return Job.objects.none()
        if self.action == "list":
            return filtered_jobs(_filters_from(self.request)).select_related("company", "category", "location").prefetch_related("skills")
        if self.action in ("retrieve", "apply"):
            qs = Job.objects.select_related("company", "category", "location").prefetch_related("skills")
            user = self.request.user
            visible = ~Q(status__in=[Job.Status.DRAFT, Job.Status.REMOVED])
            if user.is_authenticated:
                visible |= Q(posted_by=user)
            return qs.filter(visible)
        # write actions: only the recruiter's own native listings
        return (
            Job.objects.filter(posted_by=self.request.user, origin=Job.Origin.NATIVE)
            .exclude(status=Job.Status.REMOVED)
            .prefetch_related("skills")
        )

    def perform_destroy(self, job):
        if job.applications.exists():
            raise ValidationError({"detail": "This listing has applicants. Close it instead of deleting it."})
        job.delete()

    @action(detail=False, methods=["get"])
    def mine(self, request):
        qs = Job.objects.filter(posted_by=request.user, origin=Job.Origin.NATIVE).prefetch_related("skills")
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(s.JobSerializer(page, many=True, context={"request": request}).data)

    @extend_schema(request=s.ApplySerializer, responses={201: s.ApplicationSerializer})
    @action(detail=True, methods=["post"])
    def apply(self, request, pk=None):
        job = self.get_object()
        body = s.ApplySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        resume = None
        if body.validated_data.get("resume_id"):
            resume = Resume.objects.defer("content").filter(
                pk=body.validated_data["resume_id"], profile__user=request.user
            ).first()
            if resume is None:
                raise ValidationError({"resume_id": "Resume not found."})
        try:
            application = apply_to_job(request.user, job, resume=resume, cover_note=body.validated_data.get("cover_note", ""))
        except ApplicationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except IntegrityError:
            return Response({"detail": "You have already applied to this position."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(s.ApplicationSerializer(application).data, status=status.HTTP_201_CREATED)


class ApplicationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.ApplicationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return Application.objects.none()
        user = self.request.user
        qs = Application.objects.select_related("job", "student", "resume")
        if user.is_site_admin:
            pass
        elif user.is_recruiter:
            qs = qs.filter(job__posted_by=user)
        else:
            qs = qs.filter(student=user)
        stage = self.request.query_params.get("stage")
        if stage:
            qs = qs.filter(stage=stage)
        job = self.request.query_params.get("job")
        if job and job.isdigit():
            qs = qs.filter(job_id=int(job))
        return qs.order_by("-created_at")

    @extend_schema(request=s.StageSerializer, responses={200: s.ApplicationSerializer})
    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        application = self.get_object()
        body = s.StageSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            application = change_stage(request.user, application, body.validated_data["stage"], body.validated_data.get("note", ""))
        except ApplicationError as exc:
            raise PermissionDenied(str(exc)) if "own postings" in str(exc) else ValidationError({"detail": str(exc)})
        return Response(s.ApplicationSerializer(application).data)

    @extend_schema(request=None, responses={200: s.ApplicationSerializer})
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        application = self.get_object()
        try:
            application = withdraw(request.user, application)
        except ApplicationError as exc:
            raise PermissionDenied(str(exc)) if "your own" in str(exc) else ValidationError({"detail": str(exc)})
        return Response(s.ApplicationSerializer(application).data)

    @extend_schema(responses={200: s.EventSerializer(many=True)})
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        application = self.get_object()
        return Response(s.EventSerializer(application.events.select_related("actor"), many=True).data)


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = s.NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return Notification.objects.none()
        qs = self.request.user.notifications.all()
        if self.request.query_params.get("unread") == "1":
            qs = qs.filter(read_at__isnull=True)
        return qs

    @extend_schema(request=None, responses={200: None})
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        updated = request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"marked_read": updated})


class SavedJobViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = s.SavedJobSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return SavedJob.objects.none()
        return SavedJob.objects.filter(user=self.request.user).select_related("job", "job__company")

    def perform_create(self, serializer):
        if SavedJob.objects.filter(user=self.request.user, job=serializer.validated_data["job"]).exists():
            raise ValidationError({"job_id": "Already saved."})
        serializer.save(user=self.request.user)


class SkillList(generics.ListAPIView):
    serializer_class = s.SkillSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    @extend_schema(parameters=[OpenApiParameter("q", str)])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        q = self.request.query_params.get("q", "").strip()[:60]
        qs = Skill.objects.all()
        if q:
            qs = qs.filter(name__icontains=q)
        return qs.order_by("name")[:30]


class CategoryList(generics.ListAPIView):
    serializer_class = s.CategorySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        data = cached(make_key("api:categories", TAXONOMY_VERSION_KEY), lambda: [dict(x) for x in s.CategorySerializer(Category.objects.all(), many=True).data], 3600)
        return Response(data)

    def get_queryset(self):
        return Category.objects.all()


class LocationList(generics.ListAPIView):
    serializer_class = s.LocationSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def list(self, request, *args, **kwargs):
        data = cached(make_key("api:locations", TAXONOMY_VERSION_KEY), lambda: [dict(x) for x in s.LocationSerializer(Location.objects.all(), many=True).data], 3600)
        return Response(data)

    def get_queryset(self):
        return Location.objects.all()


class StudentProfileView(generics.RetrieveUpdateAPIView):
    """The signed-in student's profile: headline, skills, location and visibility."""

    serializer_class = s.StudentProfileSerializer
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def get_object(self):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        return profile


class EducationViewSet(viewsets.ModelViewSet):
    serializer_class = s.EducationSerializer
    permission_classes = [permissions.IsAuthenticated, IsStudent]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return EducationEntry.objects.none()
        return EducationEntry.objects.filter(profile__user=self.request.user)

    def perform_create(self, serializer):
        profile, _ = StudentProfile.objects.get_or_create(user=self.request.user)
        serializer.save(profile=profile)


class ResumeViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """PDF resumes, up to 5 MB each and 5 in total. Upload as multipart/form-data with a `file` field.
    Opening `url` needs the same sign-in; recruiters can open it only after the student applies to them."""

    serializer_class = s.ResumeSerializer
    permission_classes = [permissions.IsAuthenticated, IsStudent]
    parser_classes = [MultiPartParser]
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return Resume.objects.none()
        return Resume.objects.filter(profile__user=self.request.user).defer("content")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile, _ = StudentProfile.objects.get_or_create(user=request.user)
        try:
            resume = save_resume(profile, serializer.validated_data["file"])
        except DjangoValidationError as exc:
            raise ValidationError({"file": exc.messages}) from exc
        return Response(self.get_serializer(resume).data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        delete_resume(instance)

    @action(detail=True, methods=["post"])
    def primary(self, request, pk=None):
        resume = self.get_object()
        with transaction.atomic():
            Resume.objects.filter(profile=resume.profile).update(is_primary=False)
            Resume.objects.filter(pk=resume.pk).update(is_primary=True)
        resume.is_primary = True
        return Response(self.get_serializer(resume).data)
