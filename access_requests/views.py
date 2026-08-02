from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import models, transaction
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DetailView, RedirectView, TemplateView, UpdateView, View

from accounts.notifications import notify_request_decision, notify_request_reply, notify_staff_request_submitted

from .forms import AdminRequestEditForm, AdminRequestedUserFormSet, RequestForm, RequestedUserFormSet
from .models import Request, RequestMessage, RequestedUser


class HomeRedirectView(LoginRequiredMixin, RedirectView):
    permanent = False

    def get_redirect_url(self, *args, **kwargs):
        if self.request.user.is_staff:
            return reverse_lazy("requests:dashboard")
        return reverse_lazy("requests:employee_dashboard")


class RequestDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "requests/dashboard.html"

    def test_func(self):
        return self.request.user.is_staff

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "You do not have access to the admin ticket queue.")
            return HttpResponseRedirect(reverse_lazy("requests:employee_dashboard"))
        return super().handle_no_permission()

    def get_template_names(self):
        if self.request.headers.get("HX-Request") == "true":
            return ["requests/_ticket_table.html"]
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        requests_qs = Request.objects.all()
        status = self.request.GET.get("status", "")
        search = self.request.GET.get("q", "")
        if status:
            requests_qs = requests_qs.filter(status=status)
        if search:
            requests_qs = requests_qs.filter(
                models.Q(tool_platform__icontains=search)
                | models.Q(plan__icontains=search)
                | models.Q(subscription_name__icontains=search)
                | models.Q(requester__first_name__icontains=search)
                | models.Q(requester__last_name__icontains=search)
                | models.Q(requester__email__icontains=search)
            )
        context["requests"] = requests_qs
        context["status_filter"] = status
        context["search_query"] = search
        context["counts"] = {
            "total": Request.objects.count(),
            "awaiting": Request.objects.filter(status="submitted").count(),
            "clarify": Request.objects.filter(status="clarify").count(),
            "approved": Request.objects.filter(status="approved").count(),
            "denied": Request.objects.filter(status="denied").count(),
        }
        return context


class RequestCreateView(LoginRequiredMixin, UserPassesTestMixin, CreateView):
    model = Request
    form_class = RequestForm
    template_name = "requests/request_form.html"
    success_url = reverse_lazy("requests:employee_dashboard")

    def test_func(self):
        return not self.request.user.is_staff

    def handle_no_permission(self):
        return HttpResponseRedirect(reverse_lazy("requests:dashboard") if self.request.user.is_staff else reverse_lazy("accounts:login"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "formset" not in context:
            context["formset"] = RequestedUserFormSet(
                self.request.POST or None, instance=self.object or Request(), prefix="users"
            )
        return context

    def post(self, request, *args, **kwargs):
        self.object = None
        form = self.get_form()
        formset = RequestedUserFormSet(request.POST, instance=Request(), prefix="users")

        forms_valid = form.is_valid() and formset.is_valid()
        has_users = forms_valid and any(
            cd and cd.get("email") and not cd.get("DELETE") for cd in formset.cleaned_data
        )
        if not has_users and forms_valid:
            form.add_error(None, "Add at least one proposed user before submitting this request.")
            forms_valid = False

        if forms_valid:
            with transaction.atomic():
                form.instance.requester = request.user
                profile = getattr(request.user, "profile", None)
                if profile:
                    form.instance.employee_id = profile.employee_id
                    form.instance.business_group = profile.business_group
                    form.instance.business_unit = profile.business_unit
                    form.instance.group_team = profile.group_team
                self.object = form.save()
                formset.instance = self.object
                formset.save()
                self.object.recalculate_license_count()
                notify_staff_request_submitted(self.object)
            return HttpResponseRedirect(self.get_success_url())

        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class EmployeeDashboardView(LoginRequiredMixin, TemplateView):
    template_name = "requests/employee_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        requests_qs = Request.objects.filter(requester=self.request.user)
        context["requests"] = requests_qs
        context["counts"] = {
            "total": requests_qs.count(),
            "pending": requests_qs.filter(status="submitted").count(),
        }
        return context


class EmployeeSubscriptionsView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "requests/subscriptions.html"

    def test_func(self):
        return not self.request.user.is_staff

    def handle_no_permission(self):
        return HttpResponseRedirect(
            reverse_lazy("requests:dashboard") if self.request.user.is_staff else reverse_lazy("accounts:login")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        approved_qs = Request.objects.filter(requester=self.request.user, status="approved")
        context["subscriptions"] = approved_qs
        context["counts"] = {
            "active": approved_qs.count(),
            "monthly_cost": sum((r.estimated_monthly_cost for r in approved_qs), 0),
        }
        return context


class RequestDetailView(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    model = Request
    context_object_name = "ticket"
    template_name = "requests/detail.html"

    def test_func(self):
        ticket = self.get_object()
        return self.request.user.is_staff or ticket.requester_id == self.request.user.id

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "You do not have access to this request.")
            return HttpResponseRedirect(reverse_lazy("requests:dashboard") if self.request.user.is_staff else reverse_lazy("requests:employee_dashboard"))
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["thread"] = self.object.messages.select_related("sender").all()
        context["meetings"] = self.object.meetings.all()
        context["timeline_steps"] = self._build_timeline_steps(self.object)
        return context

    def _build_timeline_steps(self, ticket):
        stage_by_status = {
            "submitted": 1,
            "clarify": 1,
            "approved": 4,
            "denied": 3,
        }
        current_stage = stage_by_status.get(ticket.status, 1)
        is_denied = ticket.status == "denied"
        is_clarify = ticket.status == "clarify"
        reviewed_at = ticket.decision_at or ticket.updated_at
        reviewed_label = reviewed_at.strftime("%b %d, %Y") if reviewed_at else ""

        defs = [
            {
                "label": "Request submitted",
                "desc": "Submitted for governance review",
                "date": ticket.created_at.strftime("%b %d, %Y"),
            },
            {
                "label": "Clarification requested" if is_clarify else "Under review",
                "desc": "Reviewer asked for more detail" if is_clarify else "IT governance is reviewing your request",
                "date": reviewed_label if current_stage >= 1 else "",
            },
            {
                "label": "Compliance & finance",
                "desc": "Security and budget validation",
                "date": reviewed_label if current_stage >= 2 else "",
            },
            {
                "label": "Request denied" if is_denied else "Decision",
                "desc": ticket.decision_comment or ("Not approved" if is_denied else "Approval decision recorded"),
                "date": reviewed_label if current_stage >= 3 else "",
            },
            {
                "label": "Provisioned",
                "desc": "Licenses assigned and ready to use",
                "date": reviewed_label if ticket.status == "approved" else "",
            },
        ]

        out = []
        for i, row in enumerate(defs):
            state = "upcoming"
            if i < current_stage:
                state = "done"
            elif i == current_stage:
                state = "current"
            if is_denied and i == 3:
                state = "denied"
            if is_denied and i == 4:
                state = "upcoming"
            if ticket.status == "approved":
                state = "done"
            out.append({
                **row,
                "state": state,
                "has_date": bool(row["date"]),
            })
        return out


class RequestUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = Request
    form_class = AdminRequestEditForm
    template_name = "requests/edit.html"

    def test_func(self):
        return self.request.user.is_staff

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "Only administrators can edit requests.")
            return HttpResponseRedirect(reverse_lazy("requests:employee_dashboard"))
        return super().handle_no_permission()

    def get_success_url(self):
        return reverse_lazy("requests:detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if "formset" not in context:
            context["formset"] = AdminRequestedUserFormSet(instance=self.object, prefix="users")
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        formset = AdminRequestedUserFormSet(request.POST, instance=self.object, prefix="users")
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                before = {
                    "tool_platform": self.object.tool_platform,
                    "plan": self.object.plan,
                    "subscription_name": self.object.subscription_name,
                    "billing_cycle": self.object.billing_cycle,
                    "cost_per_license": str(self.object.cost_per_license),
                    "license_count": self.object.license_count,
                    "primary_purpose": self.object.primary_purpose,
                    "secondary_purpose": self.object.secondary_purpose,
                    "audience": self.object.audience,
                    "duration": self.object.duration,
                    "data_sensitivity": self.object.data_sensitivity,
                    "business_value": self.object.business_value,
                    "additional_security_notes": self.object.additional_security_notes,
                    "approver_signature": self.object.approver_signature,
                    "approver_confirmed": self.object.approver_confirmed,
                }
                self.object = form.save()
                formset.save()
                # Keep license count aligned to managed user rows after edits.
                current_user_count = self.object.proposed_users.count()
                if self.object.license_count != current_user_count:
                    self.object.license_count = current_user_count
                    self.object.save(update_fields=["license_count"])

                changed = []
                for key, old in before.items():
                    new = getattr(self.object, key)
                    if str(new) != str(old):
                        changed.append(key)
                if formset.has_changed():
                    changed.append("proposed_users")
                if changed:
                    RequestMessage.objects.create(
                        request=self.object,
                        sender=request.user,
                        body="Admin updated request fields: " + ", ".join(changed),
                    )

            messages.success(request, "Request updated.")
            return HttpResponseRedirect(self.get_success_url())

        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class RequestReplyView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        ticket = get_object_or_404(Request, pk=pk)
        is_participant = request.user.is_staff or ticket.requester_id == request.user.id
        if not is_participant:
            return redirect("requests:home")

        body = request.POST.get("body", "").strip()
        action = request.POST.get("action", "reply")

        if body:
            RequestMessage.objects.create(request=ticket, sender=request.user, body=body)

            if action == "clarify" and request.user.is_staff:
                ticket.status = "clarify"
                ticket.reviewer = request.user
                ticket.decision_at = timezone.now()
                ticket.decision_comment = body
                ticket.save(update_fields=["status", "reviewer", "decision_at", "decision_comment"])

            notify_request_reply(ticket, request.user, action=action)

        return redirect("requests:detail", pk=ticket.pk)


class RequestRenewView(LoginRequiredMixin, UserPassesTestMixin, View):
    def dispatch(self, request, *args, **kwargs):
        self.request_obj = get_object_or_404(Request, pk=self.kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        return (
            not self.request.user.is_staff
            and self.request_obj.requester_id == self.request.user.id
            and self.request_obj.status == "approved"
        )

    def handle_no_permission(self):
        return HttpResponseRedirect(reverse_lazy("requests:dashboard") if self.request.user.is_staff else reverse_lazy("requests:employee_dashboard"))

    def post(self, request, *args, **kwargs):
        notification_id = request.POST.get("notification_id", "").strip()
        with transaction.atomic():
            renewed_request = Request.objects.create(
                requester=request.user,
                employee_id=self.request_obj.employee_id,
                business_group=self.request_obj.business_group,
                business_unit=self.request_obj.business_unit,
                group_team=self.request_obj.group_team,
                tool_platform=self.request_obj.tool_platform,
                plan=self.request_obj.plan,
                subscription_name=self.request_obj.subscription_name,
                billing_cycle=self.request_obj.billing_cycle,
                cost_per_license=self.request_obj.cost_per_license,
                license_count=self.request_obj.license_count,
                primary_purpose=self.request_obj.primary_purpose,
                secondary_purpose=self.request_obj.secondary_purpose,
                audience=self.request_obj.audience,
                duration=self.request_obj.duration,
                business_value=self.request_obj.business_value,
                data_sensitivity=self.request_obj.data_sensitivity,
                additional_security_notes=self.request_obj.additional_security_notes,
                approver_signature=self.request_obj.approver_signature,
                approver_confirmed=self.request_obj.approver_confirmed,
                renewal_of=self.request_obj,
            )
            RequestedUser.objects.bulk_create(
                [
                    RequestedUser(
                        request=renewed_request,
                        name=user.name,
                        email=user.email,
                        team=user.team,
                        business_group=user.business_group,
                        business_unit=user.business_unit,
                    )
                    for user in self.request_obj.proposed_users.all()
                ]
            )
            renewed_request.recalculate_license_count()
            RequestMessage.objects.create(
                request=renewed_request,
                sender=request.user,
                body=f"Renewal request created from AIR-{self.request_obj.pk}.",
            )
            notify_staff_request_submitted(renewed_request)

        if notification_id:
            request.user.notifications.filter(pk=notification_id, read_at__isnull=True).update(read_at=timezone.now())
        messages.success(request, f"Renewal request AIR-{renewed_request.pk} created.")
        return redirect("requests:detail", pk=renewed_request.pk)


class RequestDecisionView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "requests/decision.html"
    action = None

    def dispatch(self, request, *args, **kwargs):
        self.request_obj = get_object_or_404(Request, pk=self.kwargs["pk"])
        # Keep admin and employee on the same tabbed detail UI. Decision endpoints
        # remain POST-only action routes.
        if request.method.lower() == "get":
            return redirect("requests:detail", pk=self.request_obj.pk)
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        return self.request.user.is_staff

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "Only administrators can take request decisions.")
            return HttpResponseRedirect(reverse_lazy("requests:employee_dashboard"))
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["request_obj"] = self.request_obj
        context["action"] = self.action
        return context

    def get_success_url(self):
        return reverse_lazy("requests:detail", args=[self.request_obj.pk])

    def post(self, request, *args, **kwargs):
        comment = request.POST.get("decision_comment", "").strip()
        if self.action == "approve":
            self.request_obj.status = "approved"
        elif self.action == "deny":
            self.request_obj.status = "denied"
        elif self.action == "clarify":
            self.request_obj.status = "clarify"
        self.request_obj.reviewer = request.user
        self.request_obj.decision_comment = comment
        self.request_obj.decision_at = timezone.now()
        self.request_obj.save()

        if self.action == "clarify" and comment:
            RequestMessage.objects.create(request=self.request_obj, sender=request.user, body=comment)

        notify_request_decision(self.request_obj)

        return HttpResponseRedirect(self.get_success_url())
