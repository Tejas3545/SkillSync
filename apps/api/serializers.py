from django.contrib.auth import password_validation
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field, inline_serializer
from rest_framework import serializers

from apps.accounts.models import Company, EducationEntry, RecruiterProfile, Resume, StudentProfile, User
from apps.applications.models import Application, ApplicationEvent
from apps.jobs.models import Job, SavedJob
from apps.notifications.models import Notification
from apps.taxonomy.models import Category, Location, Skill


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ["id", "name", "slug"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug"]


class LocationSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="__str__", read_only=True)

    class Meta:
        model = Location
        fields = ["id", "name", "state", "country", "kind", "slug", "label"]


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    full_name = serializers.CharField(max_length=120)
    role = serializers.ChoiceField(choices=[User.Role.STUDENT, User.Role.RECRUITER])
    company_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    company_website = serializers.URLField(required=False, allow_blank=True)
    is_adult = serializers.BooleanField()
    accept_terms = serializers.BooleanField()

    def validate_email(self, value):
        value = value.lower().strip()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, data):
        if not data.get("is_adult"):
            raise serializers.ValidationError({"is_adult": "You must be 18 or older to sign up."})
        if not data.get("accept_terms"):
            raise serializers.ValidationError({"accept_terms": "Accept the terms to continue."})
        if data["role"] == User.Role.RECRUITER and not data.get("company_name", "").strip():
            raise serializers.ValidationError({"company_name": "Required for recruiters."})
        password_validation.validate_password(data["password"], User(email=data["email"], full_name=data["full_name"]))
        return data

    def create(self, data):
        user = User.objects.create_user(
            email=data["email"],
            password=data["password"],
            full_name=data["full_name"].strip(),
            role=data["role"],
            is_adult=True,
            accepted_terms_at=timezone.now(),
        )
        if user.is_recruiter:
            company = Company.objects.create(name=data["company_name"].strip(), website=data.get("company_website", ""))
            RecruiterProfile.objects.create(user=user, company=company).refresh_verification()
        else:
            StudentProfile.objects.create(user=user)
        return user


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "full_name", "role", "date_joined"]
        read_only_fields = ["id", "email", "role", "date_joined"]


class CompanyBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "slug", "website", "is_verified"]


class JobSerializer(serializers.ModelSerializer):
    skills = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    skill_names = serializers.ListField(
        child=serializers.CharField(max_length=80), write_only=True, required=False, max_length=30
    )
    category = serializers.SlugRelatedField(slug_field="slug", queryset=Category.objects.all(), required=False, allow_null=True)
    location = serializers.SlugRelatedField(slug_field="slug", queryset=Location.objects.all(), required=False, allow_null=True)
    company = CompanyBriefSerializer(read_only=True)
    pay_label = serializers.CharField(read_only=True)
    url = serializers.CharField(source="get_absolute_url", read_only=True)

    class Meta:
        model = Job
        fields = [
            "id", "slug", "url", "origin", "title", "company", "company_name", "description", "job_type", "category",
            "work_mode", "location", "location_text", "skills", "skill_names", "experience", "pay_min", "pay_max",
            "pay_currency", "pay_period", "pay_label", "is_unpaid", "duration_months", "openings", "apply_deadline",
            "status", "source", "apply_url", "source_url", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "slug", "origin", "company", "company_name", "location_text", "pay_currency", "source", "apply_url",
            "source_url", "created_at", "updated_at",
        ]

    def validate_status(self, value):
        if value not in (Job.Status.OPEN, Job.Status.CLOSED, Job.Status.DRAFT):
            raise serializers.ValidationError("Recruiters can set open, closed or draft.")
        return value

    def validate(self, data):
        instance = self.instance
        pay_min = data.get("pay_min", getattr(instance, "pay_min", None))
        pay_max = data.get("pay_max", getattr(instance, "pay_max", None))
        unpaid = data.get("is_unpaid", getattr(instance, "is_unpaid", False))
        if unpaid:
            data["pay_min"] = data["pay_max"] = None
        elif not pay_min and not pay_max:
            raise serializers.ValidationError({"pay_min": "Add the pay or mark the role as unpaid."})
        elif pay_min and pay_max and pay_max < pay_min:
            raise serializers.ValidationError({"pay_max": "Must be at least pay_min."})
        mode = data.get("work_mode", getattr(instance, "work_mode", Job.WorkMode.ONSITE))
        location = data.get("location", getattr(instance, "location", None))
        if mode != Job.WorkMode.REMOTE and not location:
            raise serializers.ValidationError({"location": "Required for on-site and hybrid roles."})
        deadline = data.get("apply_deadline")
        if deadline and deadline < timezone.localdate():
            raise serializers.ValidationError({"apply_deadline": "Can't be in the past."})
        return data

    def _save_skills(self, job, names):
        if names is not None:
            job.skills.set(Skill.resolve_many(names))
        from apps.jobs.search import refresh_search_index

        refresh_search_index(job)

    def create(self, data):
        names = data.pop("skill_names", None)
        user = self.context["request"].user
        company = user.recruiter_profile.company
        job = Job.objects.create(
            origin=Job.Origin.NATIVE, company=company, company_name=company.name, posted_by=user, pay_currency="INR", **data
        )
        if job.location_id:
            job.location_text = str(job.location)
        self._save_skills(job, names or [])
        return job

    def update(self, job, data):
        names = data.pop("skill_names", None)
        job = super().update(job, data)
        self._save_skills(job, names)
        return job


class ApplySerializer(serializers.Serializer):
    resume_id = serializers.IntegerField(required=False)
    cover_note = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class StageSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=["applied", "shortlisted", "selected", "rejected"])
    note = serializers.CharField(required=False, allow_blank=True, max_length=280)


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.display_name", default="", read_only=True)

    class Meta:
        model = ApplicationEvent
        fields = ["from_stage", "to_stage", "actor", "note", "created_at"]


JOB_BRIEF = inline_serializer("ApplicationJob", {
    "id": serializers.IntegerField(), "title": serializers.CharField(),
    "company": serializers.CharField(), "slug": serializers.CharField(),
})
STUDENT_BRIEF = inline_serializer("ApplicationStudent", {
    "id": serializers.IntegerField(), "name": serializers.CharField(), "email": serializers.EmailField(),
})


class ApplicationSerializer(serializers.ModelSerializer):
    job = serializers.SerializerMethodField()
    student = serializers.SerializerMethodField()
    stage_label = serializers.CharField(source="get_stage_display", read_only=True)
    resume_url = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = ["id", "job", "student", "stage", "stage_label", "cover_note", "resume_url", "created_at", "updated_at"]

    @extend_schema_field(JOB_BRIEF)
    def get_job(self, obj):
        return {"id": obj.job_id, "title": obj.job.title, "company": obj.job.company_name, "slug": obj.job.slug}

    @extend_schema_field(STUDENT_BRIEF)
    def get_student(self, obj):
        return {"id": obj.student_id, "name": obj.student.display_name, "email": obj.student.email}

    @extend_schema_field(OpenApiTypes.STR)
    def get_resume_url(self, obj) -> str | None:
        return obj.resume.get_absolute_url() if obj.resume_id else None


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "title", "body", "url", "data", "read_at", "created_at"]


class SavedJobSerializer(serializers.ModelSerializer):
    job = JobSerializer(read_only=True)
    job_id = serializers.PrimaryKeyRelatedField(queryset=Job.objects.all(), source="job", write_only=True)

    class Meta:
        model = SavedJob
        fields = ["id", "job", "job_id", "created_at"]
        read_only_fields = ["id", "created_at"]


class StudentProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", max_length=120, required=False)
    skills = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    skill_names = serializers.ListField(
        child=serializers.CharField(max_length=80), write_only=True, required=False, max_length=30
    )
    location = serializers.SlugRelatedField(slug_field="slug", queryset=Location.objects.all(), required=False, allow_null=True)
    completeness = serializers.IntegerField(read_only=True)

    class Meta:
        model = StudentProfile
        fields = [
            "full_name", "headline", "about", "phone", "location", "portfolio_url", "visibility",
            "skills", "skill_names", "completeness", "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def update(self, profile, data):
        user_data = data.pop("user", {})
        names = data.pop("skill_names", None)
        profile = super().update(profile, data)
        if "full_name" in user_data:
            profile.user.full_name = user_data["full_name"].strip()
            profile.user.save(update_fields=["full_name"])
        if names is not None:
            profile.skills.set(Skill.resolve_many(names, source=Skill.Source.USER))
        return profile


class EducationSerializer(serializers.ModelSerializer):
    class Meta:
        model = EducationEntry
        fields = ["id", "institution", "degree", "field_of_study", "start_year", "end_year", "grade"]

    def validate(self, data):
        start, end = data.get("start_year"), data.get("end_year")
        if start and end and end < start:
            raise serializers.ValidationError({"end_year": "End year can't be before the start year."})
        return data


class ResumeSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)
    url = serializers.CharField(source="get_absolute_url", read_only=True)

    class Meta:
        model = Resume
        fields = ["id", "original_name", "size", "is_primary", "uploaded_at", "url", "file"]
        read_only_fields = ["id", "original_name", "size", "is_primary", "uploaded_at"]
