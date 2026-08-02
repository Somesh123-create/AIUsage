import json
import urllib.error
import urllib.request
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.models import Group
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.shortcuts import redirect
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from access_requests.models import Request

from . import msal_helper
from .notifications import calculate_request_renewal_details
from .forms import (
    EmployeeProfileForm,
    EmailAuthenticationForm,
    GroupCreateForm,
    NotificationPreferenceForm,
    UserCreateModelForm,
    UserRoleGroupForm,
)
from .models import Notification, NotificationPreference

User = get_user_model()


class RoleLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        selected_role = (
            self.request.POST.get("role")
            or self.request.GET.get("role")
            or self.request.session.get("selected_role")
            or "employee"
        )
        context["selected_role"] = selected_role
        context["azure_configured"] = settings.AZURE_SSO_CONFIGURED
        return context

    def get_success_url(self):
        if self.request.user.is_staff:
            return "/requests/admin/"
        return "/requests/employee/"

    def form_valid(self, form):
        role = self.request.POST.get("role", "employee")
        user = form.get_user()
        if role == "admin" and not user.is_staff:
            form.add_error(None, "Please sign in with an admin account when Administrator is selected.")
            return self.form_invalid(form)
        if role == "employee" and user.is_staff:
            form.add_error(None, "Please select Administrator for admin accounts.")
            return self.form_invalid(form)
        return super().form_valid(form)


class AzureLoginView(View):
    """Kick off the MSAL confidential-client auth-code flow."""

    def get(self, request, *args, **kwargs):
        if not settings.AZURE_SSO_CONFIGURED:
            messages.error(request, "Azure SSO is not configured yet.")
            return redirect("accounts:login")
        selected_role = (request.GET.get("role") or "employee").strip().lower()
        if selected_role not in {"admin", "employee"}:
            selected_role = "employee"
        request.session["selected_role"] = selected_role
        auth_url = msal_helper.get_auth_url(request)
        return redirect(auth_url)


def _fetch_graph_profile(access_token):
    query = urlencode(
        {
            "$select": "id,displayName,givenName,surname,mail,userPrincipalName,jobTitle,officeLocation,mobilePhone",
        }
    )
    return _graph_get_json(f"https://graph.microsoft.com/v1.0/me?{query}", access_token)


def _graph_get_json(url, access_token):
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


class AzureCallbackView(View):
    """Complete the auth-code flow, provision/match the local user, and log them in."""

    def get(self, request, *args, **kwargs):
        if not settings.AZURE_SSO_CONFIGURED:
            messages.error(request, "Azure SSO is not configured yet.")
            return redirect("accounts:login")

        selected_role = (request.session.get("selected_role") or "employee").strip().lower()
        if selected_role not in {"admin", "employee"}:
            selected_role = "employee"

        result = msal_helper.acquire_token_by_auth_code_response(request, request.GET)
        if not result or "access_token" not in result:
            error_description = (result or {}).get("error_description", "Sign-in failed.")
            messages.error(request, f"Microsoft sign-in failed: {error_description}")
            return redirect("accounts:login")

        try:
            profile = _fetch_graph_profile(result["access_token"])
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                messages.error(
                    request,
                    "Microsoft sign-in is missing required permissions. Ask an Azure admin to grant consent.",
                )
            else:
                messages.error(request, "Could not reach Microsoft Graph to complete sign-in.")
            return redirect("accounts:login")
        except urllib.error.URLError:
            messages.error(request, "Could not reach Microsoft Graph to complete sign-in.")
            return redirect("accounts:login")

        email = (profile.get("mail") or profile.get("userPrincipalName") or "").lower()
        if not email:
            messages.error(request, "Your Microsoft account has no email address available.")
            return redirect("accounts:login")

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "username": email,
                "first_name": profile.get("givenName", ""),
                "last_name": profile.get("surname", ""),
            },
        )
        if created:
            user.set_unusable_password()
        user.first_name = profile.get("givenName", "")
        user.last_name = profile.get("surname", "")
        user.username = email
        # Keep existing admin users as admins; new Azure users default to employee access.
        if created:
            user.is_superuser = False
            user.is_staff = False
        user.save()

        if hasattr(user, "profile"):
            user.profile.job_title = profile.get("jobTitle", "") or user.profile.job_title
            user.profile.location = profile.get("officeLocation", "") or user.profile.location
            user.profile.phone = profile.get("mobilePhone", "") or user.profile.phone
            user.profile.azure_object_id = profile.get("id", "")
            user.profile.azure_upn = (profile.get("userPrincipalName") or "").lower()
            user.profile.azure_display_name = profile.get("displayName", "")
            user.profile.azure_last_synced_at = timezone.now()
            user.profile.access_role_source = "app_admin" if user.is_staff else "employee"
            user.profile.save()

        if selected_role == "admin" and not user.is_staff:
            messages.error(request, "Please sign in with an admin account when Administrator is selected.")
            return redirect("accounts:login")
        if selected_role == "employee" and user.is_staff:
            messages.error(request, "Please select Administrator for admin accounts.")
            return redirect("accounts:login")

        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.pop("selected_role", None)
        return redirect("/requests/admin/" if user.is_staff else "/requests/employee/")


class LogoutView(View):
    def get(self, request, *args, **kwargs):
        logout(request)
        return redirect("accounts:login")


class ProfileView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "accounts/profile.html"

    def test_func(self):
        return not self.request.user.is_staff

    def handle_no_permission(self):
        return redirect("requests:dashboard" if self.request.user.is_authenticated else "accounts:login")

    def _get_preferences(self):
        preferences, _ = NotificationPreference.objects.get_or_create(user=self.request.user)
        return preferences

    def _build_subscription_cards(self):
        approved_requests = Request.objects.filter(requester=self.request.user, status="approved").order_by("-decision_at", "-created_at")
        cards = []
        for item in approved_requests:
            cards.append({"request": item, **calculate_request_renewal_details(item)})
        return cards

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        subscription_cards = self._build_subscription_cards()
        renewing_soon = [card for card in subscription_cards if card["is_renewing_soon"]]
        context["profile_form"] = kwargs.get("profile_form") or EmployeeProfileForm(instance=self.request.user.profile, user=self.request.user)
        context["notification_form"] = kwargs.get("notification_form") or NotificationPreferenceForm(instance=self._get_preferences())
        context["subscription_cards"] = subscription_cards
        context["renewing_soon_count"] = len(renewing_soon)
        context["renewing_soon_names"] = ", ".join(card["request"].display_subscription for card in renewing_soon[:3])
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action", "notifications")
        if action == "profile":
            form = EmployeeProfileForm(request.POST, instance=request.user.profile, user=request.user)
            if form.is_valid():
                form.save()
                messages.success(request, "Profile updated.")
                return HttpResponseRedirect(reverse("accounts:profile"))
            messages.error(request, "Could not update profile details.")
            return self.render_to_response(self.get_context_data(profile_form=form))

        preferences = self._get_preferences()
        form = NotificationPreferenceForm(request.POST, instance=preferences)
        if form.is_valid():
            form.save()
            messages.success(request, "Notification settings updated.")
            return HttpResponseRedirect(reverse("accounts:profile"))
        messages.error(request, "Could not update notification settings.")
        return self.render_to_response(self.get_context_data(notification_form=form))


class NotificationMarkAllReadView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
        return HttpResponseRedirect(request.POST.get("next") or reverse("requests:dashboard" if request.user.is_staff else "requests:employee_dashboard"))


class NotificationReadView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        notification = Notification.objects.filter(pk=pk, recipient=request.user).first()
        if notification and notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])
        return HttpResponseRedirect(request.POST.get("next") or request.POST.get("action_url") or reverse("accounts:profile"))


class UsersView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "accounts/users.html"

    def test_func(self):
        return self.request.user.is_staff

    def handle_no_permission(self):
        return redirect("requests:employee_dashboard" if self.request.user.is_authenticated else "accounts:login")

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action", "")
        if action == "create_group":
            form = GroupCreateForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Group created.")
            else:
                messages.error(request, form.errors.get("name", ["Could not create group."])[0])
            return HttpResponseRedirect(reverse("accounts:users"))

        if action == "create_user":
            form = UserCreateModelForm(request.POST)
            if form.is_valid():
                user = form.save()
                if hasattr(user, "profile"):
                    user.profile.access_role_source = "app_admin" if user.is_staff else "employee"
                    user.profile.save(update_fields=["access_role_source"])
                messages.success(request, "User created.")
            else:
                first_error = next(iter(form.errors.values()))[0] if form.errors else "Could not create user."
                messages.error(request, first_error)
            return HttpResponseRedirect(reverse("accounts:users"))

        if action == "update_user":
            form = UserRoleGroupForm(request.POST)
            if not form.is_valid():
                messages.error(request, "Could not update user role/groups.")
                return HttpResponseRedirect(reverse("accounts:users"))

            user = User.objects.filter(pk=form.cleaned_data["user_id"]).first()
            if not user:
                messages.error(request, "User not found.")
                return HttpResponseRedirect(reverse("accounts:users"))

            role = form.cleaned_data["role"]
            user.is_staff = role == "admin"
            # Preserve explicit superuser assignments unless user is downgraded to employee.
            if role != "admin":
                user.is_superuser = False
            user.save(update_fields=["is_staff", "is_superuser"])

            if hasattr(user, "profile"):
                user.profile.access_role_source = "app_admin" if role == "admin" else "employee"
                user.profile.save(update_fields=["access_role_source"])

            user.groups.set(form.cleaned_data["groups"])
            messages.success(request, "User role/groups updated.")
            return HttpResponseRedirect(reverse("accounts:users"))

        if action == "bulk_assign_group":
            group_id = request.POST.get("group_id", "").strip()
            user_ids = request.POST.getlist("selected_users")
            if not group_id or not user_ids:
                messages.error(request, "Select at least one user and one group.")
                return HttpResponseRedirect(reverse("accounts:users"))

            group = Group.objects.filter(pk=group_id).first()
            if not group:
                messages.error(request, "Group not found.")
                return HttpResponseRedirect(reverse("accounts:users"))

            users_qs = User.objects.filter(pk__in=user_ids)
            updated = 0
            for user in users_qs:
                user.groups.add(group)
                updated += 1

            messages.success(request, f"Assigned group '{group.name}' to {updated} user(s).")
            return HttpResponseRedirect(reverse("accounts:users"))

        messages.error(request, "Unsupported users action.")
        return HttpResponseRedirect(reverse("accounts:users"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        users = User.objects.select_related("profile").prefetch_related("groups").order_by("first_name", "last_name", "email")
        context["users"] = users
        context["all_groups"] = Group.objects.order_by("name")
        context["counts"] = {
            "total": users.count(),
            "admins": users.filter(is_staff=True).count(),
            "active": users.filter(is_active=True).count(),
        }
        context["group_create_form"] = GroupCreateForm()
        context["user_create_form"] = UserCreateModelForm()
        return context
