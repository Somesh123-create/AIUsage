from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Notification
from .models import Request, RequestMessage, RequestedUser


User = get_user_model()


class RequestUpdateViewTests(TestCase):
	def setUp(self):
		self.staff_user = User.objects.create_user(
			username="admin",
			email="admin@example.com",
			password="password123",
			first_name="Admin",
			last_name="User",
			is_staff=True,
		)
		self.employee_user = User.objects.create_user(
			username="employee",
			email="employee@example.com",
			password="password123",
			first_name="Employee",
			last_name="User",
		)
		self.request = Request.objects.create(
			requester=self.employee_user,
			employee_id="E-48213",
			business_group="Technology",
			business_unit="Platform Engineering",
			group_team="Engineering",
			tool_platform="Claude",
			plan="Claude Team",
			subscription_name="Claude for Work",
			billing_cycle="Monthly",
			cost_per_license=Decimal("30.00"),
			license_count=2,
			primary_purpose="code",
			secondary_purpose="research",
			audience="internal",
			duration="long_term",
			business_value="Accelerate code review.",
			data_sensitivity="internal",
			additional_security_notes="SSO + SCM required.",
			approver_signature="Marcus Webb",
			approver_confirmed=True,
		)
		RequestedUser.objects.create(
			request=self.request,
			name="Marcus Webb",
			email="marcus.webb@example.com",
			team="Artificial Intelligence",
			business_group="Technology",
			business_unit="Platform Engineering",
		)
		RequestedUser.objects.create(
			request=self.request,
			name="Lena Ortiz",
			email="lena.ortiz@example.com",
			team="Marketing",
			business_group="Technology",
			business_unit="Platform Engineering",
		)

	def _edit_url(self):
		return reverse("requests:edit", args=[self.request.pk])

	def _build_post_data(self):
		users = list(self.request.proposed_users.order_by("pk"))
		return {
			"tool_platform": "Claude",
			"plan": "Claude Pro",
			"subscription_name": "Claude for Work",
			"billing_cycle": "Annual",
			"cost_per_license": "20.00",
			"license_count": str(len(users)),
			"primary_purpose": "analysis",
			"secondary_purpose": "research",
			"audience": "internal",
			"duration": "pilot",
			"business_value": "Reduced review time for the backend team.",
			"data_sensitivity": "internal",
			"additional_security_notes": "Retention disabled by DPA.",
			"approver_signature": "Admin User",
			"approver_confirmed": "on",
			"users-TOTAL_FORMS": str(len(users)),
			"users-INITIAL_FORMS": str(len(users)),
			"users-MIN_NUM_FORMS": "0",
			"users-MAX_NUM_FORMS": "15",
			"users-0-id": str(users[0].pk),
			"users-0-name": "Marcus Webb",
			"users-0-email": "marcus.webb@example.com",
			"users-0-team": "Managed Services",
			"users-0-business_group": "Technology",
			"users-0-business_unit": "Platform Engineering",
			"users-1-id": str(users[1].pk),
			"users-1-name": "Lena Ortiz",
			"users-1-email": "lena.ortiz@example.com",
			"users-1-team": "Marketing",
			"users-1-business_group": "Technology",
			"users-1-business_unit": "Platform Engineering",
		}

	def test_staff_can_load_edit_page(self):
		self.client.force_login(self.staff_user)

		response = self.client.get(self._edit_url())

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Edit mode")
		self.assertContains(response, "Save changes")

	def test_non_staff_redirected_from_edit_page(self):
		self.client.force_login(self.employee_user)

		response = self.client.get(self._edit_url())

		self.assertRedirects(response, reverse("requests:employee_dashboard"))

	def test_non_staff_redirect_renders_error_message_payload(self):
		self.client.force_login(self.employee_user)

		response = self.client.get(self._edit_url(), follow=True)

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "django-messages-data")
		self.assertContains(response, "Only administrators can edit requests.")

	def test_admin_post_updates_request_and_approval_fields(self):
		self.client.force_login(self.staff_user)

		response = self.client.post(self._edit_url(), data=self._build_post_data())

		self.assertRedirects(response, reverse("requests:detail", args=[self.request.pk]))
		self.request.refresh_from_db()
		self.assertEqual(self.request.plan, "Claude Pro")
		self.assertEqual(self.request.billing_cycle, "Annual")
		self.assertEqual(self.request.primary_purpose, "analysis")
		self.assertEqual(self.request.duration, "pilot")
		self.assertEqual(self.request.approver_signature, "Admin User")
		self.assertTrue(self.request.approver_confirmed)
		self.assertEqual(self.request.cost_per_license, Decimal("20.00"))
		self.assertTrue(
			RequestMessage.objects.filter(
				request=self.request,
				sender=self.staff_user,
				body__icontains="Admin updated request fields:",
			).exists()
		)

	def test_admin_post_keeps_license_count_in_sync_with_proposed_users(self):
		self.client.force_login(self.staff_user)
		data = self._build_post_data()
		data["users-1-DELETE"] = "on"
		data["license_count"] = "2"

		response = self.client.post(self._edit_url(), data=data)

		self.assertRedirects(response, reverse("requests:detail", args=[self.request.pk]))
		self.request.refresh_from_db()
		self.assertEqual(self.request.proposed_users.count(), 1)
		self.assertEqual(self.request.license_count, 1)


class RequestNotificationFlowTests(TestCase):
	def setUp(self):
		self.staff_user = User.objects.create_user(
			username="staff@example.com",
			email="staff@example.com",
			password="password123",
			first_name="Staff",
			last_name="User",
			is_staff=True,
		)
		self.employee_user = User.objects.create_user(
			username="requester@example.com",
			email="requester@example.com",
			password="password123",
			first_name="Requester",
			last_name="User",
		)
		self.request = Request.objects.create(
			requester=self.employee_user,
			employee_id="E-10001",
			business_group="Technology",
			business_unit="Platform Engineering",
			group_team="Backend",
			tool_platform="GitHub Copilot",
			plan="GitHub Copilot Business",
			subscription_name="GitHub Copilot",
			billing_cycle="Monthly",
			cost_per_license=Decimal("19.00"),
			license_count=1,
			status="submitted",
			primary_purpose="code",
			audience="internal",
		)
		RequestedUser.objects.create(
			request=self.request,
			name="Requester User",
			email="requester@example.com",
			team="Engineering",
			business_group="Technology",
			business_unit="Platform Engineering",
		)

	def test_approval_creates_requester_notification(self):
		self.client.force_login(self.staff_user)

		response = self.client.post(
			reverse("requests:approve", args=[self.request.pk]),
			data={"decision_comment": "Approved for rollout."},
		)

		self.assertRedirects(response, reverse("requests:detail", args=[self.request.pk]))
		self.assertTrue(
			Notification.objects.filter(
				recipient=self.employee_user,
				related_request=self.request,
				notification_type=Notification.TYPE_REQUEST_APPROVED,
			).exists()
		)

	def test_employee_reply_creates_notification_for_reviewer(self):
		self.request.status = "clarify"
		self.request.reviewer = self.staff_user
		self.request.decision_at = timezone.now()
		self.request.save(update_fields=["status", "reviewer", "decision_at"])
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("requests:reply", args=[self.request.pk]),
			data={"action": "reply", "body": "Here is the extra information."},
		)

		self.assertRedirects(response, reverse("requests:detail", args=[self.request.pk]))
		self.assertTrue(
			Notification.objects.filter(
				recipient=self.staff_user,
				related_request=self.request,
				notification_type=Notification.TYPE_REQUEST_REPLY,
			).exists()
		)

	def test_renew_action_clones_request_and_notifies_staff(self):
		self.request.status = "approved"
		self.request.decision_at = timezone.now() - timedelta(days=25)
		self.request.save(update_fields=["status", "decision_at"])
		renewal_notification = Notification.objects.create(
			recipient=self.employee_user,
			notification_type=Notification.TYPE_SUBSCRIPTION_RENEWAL,
			title="GitHub Copilot expiring soon",
			related_request=self.request,
		)
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("requests:renew", args=[self.request.pk]),
			data={"notification_id": str(renewal_notification.pk)},
		)

		new_request = Request.objects.exclude(pk=self.request.pk).get()
		self.assertRedirects(response, reverse("requests:detail", args=[new_request.pk]))
		self.assertEqual(new_request.renewal_of_id, self.request.pk)
		self.assertEqual(new_request.status, "submitted")
		self.assertEqual(new_request.proposed_users.count(), 1)
		self.assertTrue(
			Notification.objects.filter(
				recipient=self.staff_user,
				related_request=new_request,
				notification_type=Notification.TYPE_RENEWAL_REQUEST,
			).exists()
		)
		renewal_notification.refresh_from_db()
		self.assertIsNotNone(renewal_notification.read_at)
