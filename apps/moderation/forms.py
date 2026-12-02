from django import forms

from apps.accounts.forms import StyledFormMixin

from .models import Report


class ReportForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Report
        fields = ["reason", "details"]
        widgets = {"reason": forms.RadioSelect, "details": forms.Textarea(attrs={"rows": 3})}
        labels = {"details": "Anything else moderators should know (optional)"}
