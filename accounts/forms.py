from django import forms
from django.contrib.auth.models import Group
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _

from .models import EmployeeProfile, NotificationPreference

User = get_user_model()


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label=_("Email"),
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )

    error_messages = {
        "invalid_login": _(
            "Please enter a correct email and password. Note that both fields may be case-sensitive."
        ),
        "inactive": _(
            "This account is inactive."
        ),
    }


class GroupCreateForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ["name"]

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Group name is required.")
        if Group.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A group with this name already exists.")
        return name


class UserRoleGroupForm(forms.Form):
    ROLE_CHOICES = (("employee", "Employee"), ("admin", "Admin"))

    user_id = forms.IntegerField(min_value=1)
    role = forms.ChoiceField(choices=ROLE_CHOICES)
    groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={"size": 4}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["groups"].queryset = Group.objects.order_by("name")

    def clean_user_id(self):
        user_id = self.cleaned_data["user_id"]
        if not User.objects.filter(pk=user_id).exists():
            raise forms.ValidationError("User not found.")
        return user_id


class UserCreateModelForm(forms.ModelForm):
    ROLE_CHOICES = (("employee", "Employee"), ("admin", "Admin"))

    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    role = forms.ChoiceField(choices=ROLE_CHOICES, initial="employee")
    group = forms.ModelChoiceField(queryset=Group.objects.order_by("name"), required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].widget.attrs.update({"placeholder": "Jane"})
        self.fields["last_name"].widget.attrs.update({"placeholder": "Doe"})
        self.fields["email"].widget.attrs.update({"placeholder": "jane.doe@company.com", "autocomplete": "email"})
        self.fields["password"].widget.attrs.update({"placeholder": "Temporary password"})

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if not email:
            raise forms.ValidationError("Email is required.")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["email"]
        user.is_staff = self.cleaned_data["role"] == "admin"
        if not user.is_staff:
            user.is_superuser = False
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
            selected_group = self.cleaned_data.get("group")
            user.groups.set([selected_group] if selected_group else [])
        return user


class NotificationPreferenceForm(forms.ModelForm):
    class Meta:
        model = NotificationPreference
        fields = [
            "request_status_updates",
            "clarification_requests",
            "approvals_and_provisioning",
            "subscription_expiry_reminders",
            "weekly_digest",
            "product_news",
        ]


class EmployeeProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)

    class Meta:
        model = EmployeeProfile
        fields = ["phone", "location", "timezone"]

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["first_name"].widget.attrs.update({"placeholder": "First name"})
        self.fields["last_name"].widget.attrs.update({"placeholder": "Last name"})
        self.fields["phone"].widget.attrs.update({"placeholder": "+1 (555) 555-0100"})
        self.fields["location"].widget.attrs.update({"placeholder": "San Francisco, CA"})
        self.fields["timezone"].widget.attrs.update({"placeholder": "Pacific (PT)"})

    def clean_first_name(self):
        first_name = (self.cleaned_data.get("first_name") or "").strip()
        if not first_name:
            raise forms.ValidationError("First name is required.")
        return first_name

    def save(self, commit=True):
        profile = super().save(commit=False)
        self.user.first_name = self.cleaned_data["first_name"].strip()
        self.user.last_name = (self.cleaned_data.get("last_name") or "").strip()
        if commit:
            self.user.save(update_fields=["first_name", "last_name"])
            profile.save()
        return profile
