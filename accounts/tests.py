from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Notification
from access_requests.models import Request


User = get_user_model()


class ProfileViewTests(TestCase):
	def setUp(self):
		self.employee_user = User.objects.create_user(
			username="employee@example.com",
			email="employee@example.com",
			password="password123",
			first_name="Sagar",
			last_name="Upadhyay",
		)
		self.employee_user.profile.employee_id = "101003"
		self.employee_user.profile.business_group = "BGS"
		self.employee_user.profile.business_unit = "BGS-BUS"
		self.employee_user.profile.group_team = "BGS-BUS"
		self.employee_user.profile.job_title = "Senior Software Engineer"
		self.employee_user.profile.location = "San Francisco, CA"
		self.employee_user.profile.phone = "+1 (415) 555-0142"
		self.employee_user.profile.timezone = "Pacific (PT)"
		self.employee_user.profile.save()

		self.admin_user = User.objects.create_user(
			username="admin@example.com",
			email="admin@example.com",
			password="password123",
			first_name="Admin",
			last_name="User",
			is_staff=True,
		)

		Request.objects.create(
			requester=self.employee_user,
			tool_platform="Claude",
			plan="Claude Team",
			subscription_name="Anthropic - Claude for Work",
			billing_cycle="Annual",
			cost_per_license=Decimal("30.00"),
			license_count=1,
			status="approved",
			decision_at=timezone.now(),
		)
		Request.objects.create(
			requester=self.employee_user,
			tool_platform="GitHub Copilot",
			plan="GitHub Copilot Business",
			subscription_name="GitHub Copilot",
			billing_cycle="Monthly",
			cost_per_license=Decimal("19.00"),
			license_count=1,
			status="denied",
		)
		Request.objects.create(
			requester=self.admin_user,
			tool_platform="Microsoft Copilot",
			plan="Microsoft Copilot",
			subscription_name="Microsoft 365 Copilot",
			billing_cycle="Annual",
			cost_per_license=Decimal("30.00"),
			license_count=1,
			status="approved",
			decision_at=timezone.now(),
		)

	def test_employee_can_load_profile_page(self):
		self.client.force_login(self.employee_user)

		response = self.client.get(reverse("accounts:profile"))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Notification settings")
		self.assertContains(response, "My subscriptions")

	def test_admin_is_redirected_from_profile_page(self):
		self.client.force_login(self.admin_user)

		response = self.client.get(reverse("accounts:profile"))

		self.assertRedirects(response, reverse("requests:dashboard"))

	def test_profile_context_shows_only_approved_subscriptions_for_employee(self):
		self.client.force_login(self.employee_user)

		response = self.client.get(reverse("accounts:profile"))

		subscription_cards = response.context["subscription_cards"]
		self.assertEqual(len(subscription_cards), 1)
		self.assertEqual(subscription_cards[0]["request"].subscription_name, "Anthropic - Claude for Work")

	def test_notification_settings_post_persists_preferences(self):
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("accounts:profile"),
			data={
				"request_status_updates": "on",
				"clarification_requests": "",
				"approvals_and_provisioning": "on",
				"subscription_expiry_reminders": "",
				"weekly_digest": "on",
				"product_news": "on",
			},
		)

		self.assertRedirects(response, reverse("accounts:profile"))
		preferences = self.employee_user.notification_preferences
		preferences.refresh_from_db()
		self.assertTrue(preferences.request_status_updates)
		self.assertFalse(preferences.clarification_requests)
		self.assertTrue(preferences.approvals_and_provisioning)
		self.assertFalse(preferences.subscription_expiry_reminders)
		self.assertTrue(preferences.weekly_digest)
		self.assertTrue(preferences.product_news)

	def test_profile_post_updates_employee_managed_fields(self):
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("accounts:profile"),
			data={
				"action": "profile",
				"first_name": "Sagar",
				"last_name": "Updated",
				"phone": "+1 (415) 555-0199",
				"location": "Seattle, WA",
				"timezone": "Pacific Northwest",
			},
		)

		self.assertRedirects(response, reverse("accounts:profile"))
		self.employee_user.refresh_from_db()
		self.employee_user.profile.refresh_from_db()
		self.assertEqual(self.employee_user.last_name, "Updated")
		self.assertEqual(self.employee_user.profile.phone, "+1 (415) 555-0199")
		self.assertEqual(self.employee_user.profile.location, "Seattle, WA")
		self.assertEqual(self.employee_user.profile.timezone, "Pacific Northwest")

	def test_success_message_is_rendered_in_global_toast_payload(self):
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("accounts:profile"),
			data={
				"request_status_updates": "on",
				"clarification_requests": "on",
				"approvals_and_provisioning": "on",
				"subscription_expiry_reminders": "on",
				"weekly_digest": "",
				"product_news": "",
			},
			follow=True,
		)

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "django-messages-data")
		self.assertContains(response, "Notification settings updated.")


class NotificationHeaderTests(TestCase):
	def setUp(self):
		self.employee_user = User.objects.create_user(
			username="notify-employee@example.com",
			email="notify-employee@example.com",
			password="password123",
			first_name="Notify",
			last_name="Employee",
		)
		self.admin_user = User.objects.create_user(
			username="notify-admin@example.com",
			email="notify-admin@example.com",
			password="password123",
			first_name="Notify",
			last_name="Admin",
			is_staff=True,
		)

	def test_profile_request_generates_renewal_notification_in_header(self):
		Request.objects.create(
			requester=self.employee_user,
			tool_platform="GitHub Copilot",
			plan="GitHub Copilot Business",
			subscription_name="GitHub Copilot",
			billing_cycle="Monthly",
			cost_per_license=Decimal("19.00"),
			license_count=1,
			status="approved",
			decision_at=timezone.now() - timedelta(days=24),
		)
		self.client.force_login(self.employee_user)

		response = self.client.get(reverse("accounts:profile"))

		self.assertEqual(response.status_code, 200)
		self.assertTrue(
			Notification.objects.filter(
				recipient=self.employee_user,
				notification_type=Notification.TYPE_SUBSCRIPTION_RENEWAL,
			).exists()
		)
		self.assertContains(response, "GitHub Copilot expiring soon")

	def test_mark_all_read_only_updates_current_user_notifications(self):
		notification = Notification.objects.create(
			recipient=self.employee_user,
			notification_type=Notification.TYPE_REQUEST_APPROVED,
			title="AIR-1001 approved",
		)
		other_notification = Notification.objects.create(
			recipient=self.admin_user,
			notification_type=Notification.TYPE_REQUEST_SUBMITTED,
			title="AIR-1002 submitted",
		)
		self.client.force_login(self.employee_user)

		response = self.client.post(
			reverse("accounts:notifications_mark_all_read"),
			data={"next": reverse("accounts:profile")},
		)

		self.assertRedirects(response, reverse("accounts:profile"))
		notification.refresh_from_db()
		other_notification.refresh_from_db()
		self.assertIsNotNone(notification.read_at)
		self.assertIsNone(other_notification.read_at)
