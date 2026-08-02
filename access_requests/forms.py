from django import forms
from django.forms import inlineformset_factory

from .models import Request, RequestedUser, PLAN_PRICING


class RequestForm(forms.ModelForm):
    approver_confirmed = forms.BooleanField(
        required=True,
        error_messages={"required": "Your BU head (or above) must approve this request before it can be submitted."},
    )

    class Meta:
        model = Request
        fields = [
            "tool_platform",
            "plan",
            "subscription_name",
            "billing_cycle",
            "primary_purpose",
            "secondary_purpose",
            "audience",
            "duration",
            "business_value",
            "data_sensitivity",
            "additional_security_notes",
            "approver_signature",
            "approver_confirmed",
        ]
        widgets = {
            "business_value": forms.Textarea(attrs={"rows": 3}),
            "additional_security_notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # These fields are displayed in the sticky summary panel outside <form id="request-form">.
        # Binding with the HTML `form` attribute ensures they are included in POST.
        self.fields["approver_confirmed"].widget.attrs["form"] = "request-form"
        self.fields["approver_signature"].widget.attrs["form"] = "request-form"

    def clean(self):
        cleaned = super().clean()
        plan = cleaned.get("plan")
        if plan and plan in PLAN_PRICING:
            cleaned["cost_per_license"] = PLAN_PRICING[plan]
        if not cleaned.get("approver_signature", "").strip():
            self.add_error("approver_signature", "A digital signature is required to submit this request.")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.cost_per_license = self.cleaned_data.get("cost_per_license", obj.cost_per_license)
        if commit:
            obj.save()
        return obj


TEAM_OPTIONS = ["Artificial Intelligence", "Marketing", "Managed Services", "Digital Experience"]
BUSINESS_GROUP_OPTIONS = ["BG1", "BG2", "BG3", "BG4", "BG5"]
BUSINESS_UNIT_OPTIONS = ["BU1", "BU2", "BU3", "BU4", "BU5"]


def _select_with_placeholder(options, placeholder):
    choices = [("", placeholder)] + [(opt, opt) for opt in options]
    return forms.Select(choices=choices)


RequestedUserFormSet = inlineformset_factory(
    Request,
    RequestedUser,
    fields=["name", "email", "team", "business_group", "business_unit"],
    widgets={
        "team": _select_with_placeholder(TEAM_OPTIONS, "Team…"),
        "business_group": _select_with_placeholder(BUSINESS_GROUP_OPTIONS, "Business group…"),
        "business_unit": _select_with_placeholder(BUSINESS_UNIT_OPTIONS, "Business unit…"),
    },
    extra=2,
    max_num=15,
    validate_max=True,
    can_delete=True,
)


class AdminRequestEditForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = [
            "tool_platform",
            "plan",
            "subscription_name",
            "billing_cycle",
            "cost_per_license",
            "license_count",
            "primary_purpose",
            "secondary_purpose",
            "audience",
            "duration",
            "business_value",
            "data_sensitivity",
            "additional_security_notes",
            "approver_signature",
            "approver_confirmed",
        ]
        widgets = {
            "business_value": forms.Textarea(attrs={"rows": 3}),
            "additional_security_notes": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        plan = cleaned.get("plan")
        if plan and plan in PLAN_PRICING:
            cost = cleaned.get("cost_per_license")
            if cost in (None, ""):
                cleaned["cost_per_license"] = PLAN_PRICING[plan]

        approver_confirmed = cleaned.get("approver_confirmed")
        signature = (cleaned.get("approver_signature") or "").strip()
        if approver_confirmed and not signature:
            self.add_error("approver_signature", "A digital signature is required when approval is confirmed.")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.cost_per_license = self.cleaned_data.get("cost_per_license", obj.cost_per_license)
        if commit:
            obj.save()
        return obj


AdminRequestedUserFormSet = inlineformset_factory(
    Request,
    RequestedUser,
    fields=["name", "email", "team", "business_group", "business_unit"],
    widgets={
        "team": _select_with_placeholder(TEAM_OPTIONS, "Team…"),
        "business_group": _select_with_placeholder(BUSINESS_GROUP_OPTIONS, "Business group…"),
        "business_unit": _select_with_placeholder(BUSINESS_UNIT_OPTIONS, "Business unit…"),
    },
    extra=0,
    max_num=15,
    validate_max=True,
    can_delete=True,
)

