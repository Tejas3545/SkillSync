from django import forms
from django.utils import timezone

from apps.accounts.forms import SkillsField, StyledFormMixin
from apps.taxonomy.models import Category, Location, Skill

from .models import Job


class JobForm(StyledFormMixin, forms.ModelForm):
    skills_input = SkillsField(label="Required skills", help_text="Separate with commas, for example: Python, SQL, Git")
    location = forms.ModelChoiceField(queryset=Location.objects.all(), required=False, empty_label="Choose a location")
    category = forms.ModelChoiceField(queryset=Category.objects.all(), empty_label="Choose a category")
    publish = forms.BooleanField(required=False, initial=True, label="Publish now (untick to save as a draft)")

    class Meta:
        model = Job
        fields = [
            "title", "job_type", "category", "work_mode", "location", "experience", "openings",
            "pay_min", "pay_max", "pay_period", "is_unpaid", "duration_months", "apply_deadline", "description",
        ]
        labels = {
            "job_type": "Type",
            "pay_min": "Pay from (INR)",
            "pay_max": "Pay up to (INR)",
            "pay_period": "Paid",
            "is_unpaid": "This role is unpaid",
            "duration_months": "Duration in months (internships)",
            "apply_deadline": "Apply by",
        }
        widgets = {
            "apply_deadline": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 10}),
            "pay_min": forms.NumberInput(attrs={"min": 0, "step": 500}),
            "pay_max": forms.NumberInput(attrs={"min": 0, "step": 500}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["description"].help_text = "Responsibilities, what the candidate will learn, and how selection works."
        if self.instance.pk:
            self.fields["skills_input"].initial = ", ".join(self.instance.skills.values_list("name", flat=True))
            self.fields["publish"].initial = self.instance.status == Job.Status.OPEN

    def clean(self):
        data = super().clean()
        pay_min, pay_max = data.get("pay_min"), data.get("pay_max")
        if data.get("is_unpaid"):
            data["pay_min"] = data["pay_max"] = None
        else:
            if not pay_min and not pay_max:
                self.add_error("pay_min", "Add the pay, or tick 'This role is unpaid'. Students deserve to know.")
            if pay_min and pay_max and pay_max < pay_min:
                self.add_error("pay_max", "The upper limit must be at least the lower limit.")
        if data.get("work_mode") != Job.WorkMode.REMOTE and not data.get("location"):
            self.add_error("location", "Choose a location for on-site or hybrid roles.")
        deadline = data.get("apply_deadline")
        if deadline and deadline < timezone.localdate() and "apply_deadline" in self.changed_data:
            self.add_error("apply_deadline", "The deadline can't be in the past.")
        if data.get("job_type") == Job.Type.INTERNSHIP and data.get("duration_months") in (None, 0):
            self.add_error("duration_months", "Add how many months the internship lasts.")
        if len((data.get("description") or "").strip()) < 80:
            self.add_error("description", "Write at least a few sentences (80+ characters) so students know what the role involves.")
        return data

    def save_for(self, recruiter) -> Job:
        job = super().save(commit=False)
        company = recruiter.recruiter_profile.company
        job.origin = Job.Origin.NATIVE
        job.company = company
        job.company_name = company.name
        job.posted_by = recruiter
        job.pay_currency = "INR"
        if job.status not in (Job.Status.REMOVED,):
            job.status = Job.Status.OPEN if self.cleaned_data.get("publish") else Job.Status.DRAFT
        job.location_text = str(job.location) if job.location else ("Remote" if job.work_mode == Job.WorkMode.REMOTE else "")
        if not job.pk:
            job.created_at = timezone.now()
        job.save()
        job.skills.set(Skill.resolve_many(self.cleaned_data["skills_input"]))
        from .search import refresh_search_index

        refresh_search_index(job)
        return job


SORTS = {
    "relevance": "Best match",
    "newest": "Newest",
    "deadline": "Deadline soonest",
    "pay": "Highest pay",
}
