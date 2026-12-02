import re

from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.taxonomy.models import Location, Skill

from .models import Company, EducationEntry, RecruiterProfile, StudentProfile, User

PHONE_RE = re.compile(r"^\+?[0-9][0-9\s-]{6,18}$")


def clean_phone(value: str) -> str:
    value = (value or "").strip()
    if value and not PHONE_RE.match(value):
        raise ValidationError("Enter a valid phone number, for example +91 9876543210.")
    return value


class StyledFormMixin:
    """Adds consistent CSS classes and autocomplete hints to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect, forms.CheckboxSelectMultiple)):
                continue
            css = "input"
            if isinstance(widget, forms.Select):
                css = "input select"
            elif isinstance(widget, forms.Textarea):
                css = "input textarea"
                widget.attrs.setdefault("rows", 4)
            widget.attrs["class"] = (widget.attrs.get("class", "") + " " + css).strip()


class RegisterForm(StyledFormMixin, forms.Form):
    role = forms.ChoiceField(
        choices=[(User.Role.STUDENT, "I'm looking for work"), (User.Role.RECRUITER, "I'm hiring")],
        widget=forms.RadioSelect,
        initial=User.Role.STUDENT,
    )
    full_name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 8 characters. Avoid common passwords.",
    )
    company_name = forms.CharField(max_length=120, required=False, label="Company name")
    company_website = forms.URLField(
        required=False, label="Company website", help_text="Sign up with an email on this domain to get a verified badge.",
        assume_scheme="https",
    )
    is_adult = forms.BooleanField(label="I am 18 years or older.")
    accept_terms = forms.BooleanField(label="I agree to the Terms and the Privacy notice.")

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"]).lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists. Try signing in.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("role") == User.Role.RECRUITER and not (data.get("company_name") or "").strip():
            self.add_error("company_name", "Tell us which company you are hiring for.")
        password = data.get("password")
        if password:
            probe = User(email=data.get("email") or "", full_name=data.get("full_name") or "")
            try:
                password_validation.validate_password(password, probe)
            except ValidationError as exc:
                self.add_error("password", exc)
        return data

    def save(self) -> User:
        data = self.cleaned_data
        user = User.objects.create_user(
            email=data["email"],
            password=data["password"],
            full_name=data["full_name"].strip(),
            role=data["role"],
            is_adult=True,
            accepted_terms_at=timezone.now(),
        )
        if user.role == User.Role.RECRUITER:
            company = Company.objects.create(name=data["company_name"].strip(), website=data.get("company_website") or "")
            profile = RecruiterProfile.objects.create(user=user, company=company)
            profile.refresh_verification()
        else:
            StudentProfile.objects.create(user=user)
        return user


class LoginForm(StyledFormMixin, AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    error_messages = {
        "invalid_login": "That email and password don't match an account.",
        "inactive": "This account has been deactivated.",
    }


class SkillsField(forms.CharField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("max_length", 1200)
        kwargs.setdefault("help_text", "Separate skills with commas. Suggestions appear as you type.")
        super().__init__(*args, **kwargs)
        self.widget.attrs.update({"data-skill-input": "", "list": "skill-suggestions", "autocomplete": "off"})

    def to_python(self, value):
        value = super().to_python(value)
        labels = [part.strip() for part in (value or "").split(",") if part.strip()]
        if len(labels) > 30:
            raise ValidationError("Add up to 30 skills.")
        for label in labels:
            if len(label) > 80:
                raise ValidationError("Each skill must be under 80 characters.")
        return labels


class StudentProfileForm(StyledFormMixin, forms.ModelForm):
    full_name = forms.CharField(max_length=120)
    skills_input = SkillsField(label="Skills")
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(kind=Location.Kind.CITY), required=False, empty_label="Choose a city"
    )

    class Meta:
        model = StudentProfile
        fields = ["headline", "about", "phone", "location", "portfolio_url", "visibility"]
        labels = {"portfolio_url": "Portfolio or GitHub link", "visibility": "Who can see my profile"}
        widgets = {"phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].initial = self.instance.user.full_name
        if self.instance.pk:
            self.fields["skills_input"].initial = ", ".join(self.instance.skills.values_list("name", flat=True))
        self.order_fields(["full_name", "headline", "location", "phone", "portfolio_url", "skills_input", "about", "visibility"])

    def clean_phone(self):
        return clean_phone(self.cleaned_data.get("phone"))

    def save(self, commit=True):
        profile = super().save(commit=commit)
        user = profile.user
        user.full_name = self.cleaned_data["full_name"].strip()
        user.save(update_fields=["full_name"])
        profile.skills.set(Skill.resolve_many(self.cleaned_data["skills_input"]))
        return profile


class EducationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = EducationEntry
        fields = ["institution", "degree", "field_of_study", "start_year", "end_year", "grade"]

    def clean(self):
        data = super().clean()
        start, end = data.get("start_year"), data.get("end_year")
        this_year = timezone.localdate().year
        if start and not 1950 <= start <= this_year + 1:
            self.add_error("start_year", "Enter a realistic start year.")
        if end and not 1950 <= end <= this_year + 8:
            self.add_error("end_year", "Enter a realistic end year.")
        if start and end and end < start:
            self.add_error("end_year", "The end year can't be before the start year.")
        return data


class ResumeUploadForm(forms.Form):
    file = forms.FileField(label="Resume (PDF, up to 5 MB)", widget=forms.ClearableFileInput(attrs={"accept": "application/pdf,.pdf"}))
    consent = forms.BooleanField(
        label="I understand recruiters I apply to can view this resume, and I can delete it at any time."
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > settings.RESUME_MAX_BYTES:
            raise ValidationError("The file is larger than 5 MB.")
        if not upload.name.lower().endswith(".pdf"):
            raise ValidationError("Upload a PDF file.")
        head = upload.read(5)
        upload.seek(0)
        if head != b"%PDF-":
            raise ValidationError("This file is not a valid PDF.")
        return upload


class CompanyForm(StyledFormMixin, forms.ModelForm):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(kind=Location.Kind.CITY), required=False, empty_label="Choose a city"
    )

    class Meta:
        model = Company
        fields = ["name", "website", "industry", "size", "location", "about"]
        labels = {"name": "Company name", "about": "About the company"}


class RecruiterProfileForm(StyledFormMixin, forms.ModelForm):
    full_name = forms.CharField(max_length=120)

    class Meta:
        model = RecruiterProfile
        fields = ["title", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].initial = self.instance.user.full_name
        self.order_fields(["full_name", "title", "phone"])

    def clean_phone(self):
        return clean_phone(self.cleaned_data.get("phone"))

    def save(self, commit=True):
        profile = super().save(commit=commit)
        profile.user.full_name = self.cleaned_data["full_name"].strip()
        profile.user.save(update_fields=["full_name"])
        return profile


class DeleteAccountForm(StyledFormMixin, forms.Form):
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}), label="Confirm with your password")

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise ValidationError("That password is not correct.")
        return password
