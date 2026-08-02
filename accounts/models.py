from django.contrib.auth import get_user_model
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

User = get_user_model()

class EmployeeProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    employee_id = models.CharField(max_length=50, blank=True)
    business_group = models.CharField(max_length=100, blank=True)
    business_unit = models.CharField(max_length=100, blank=True)
    group_team = models.CharField(max_length=100, blank=True)
    job_title = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    location = models.CharField(max_length=150, blank=True)
    timezone = models.CharField(max_length=100, blank=True)
    azure_object_id = models.CharField(max_length=150, blank=True)
    azure_upn = models.CharField(max_length=254, blank=True)
    azure_display_name = models.CharField(max_length=255, blank=True)
    azure_groups_json = models.JSONField(default=list, blank=True)
    azure_last_synced_at = models.DateTimeField(null=True, blank=True)
    access_role_source = models.CharField(
        max_length=20,
        choices=[
            ("root_admin", "Root admin"),
            ("app_admin", "App admin"),
            ("employee", "Employee"),
            ("blocked", "Blocked"),
            ("manual", "Manual"),
        ],
        default="manual",
    )

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class NotificationPreference(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="notification_preferences")
    request_status_updates = models.BooleanField(default=True)
    clarification_requests = models.BooleanField(default=True)
    approvals_and_provisioning = models.BooleanField(default=True)
    subscription_expiry_reminders = models.BooleanField(default=True)
    weekly_digest = models.BooleanField(default=False)
    product_news = models.BooleanField(default=False)

    def __str__(self):
        return f"Notification preferences for {self.user.get_full_name() or self.user.username}"


class Notification(models.Model):
    TYPE_REQUEST_SUBMITTED = "request_submitted"
    TYPE_REQUEST_CLARIFICATION = "request_clarification"
    TYPE_REQUEST_REPLY = "request_reply"
    TYPE_REQUEST_APPROVED = "request_approved"
    TYPE_REQUEST_DENIED = "request_denied"
    TYPE_SUBSCRIPTION_RENEWAL = "subscription_renewal"
    TYPE_RENEWAL_REQUEST = "renewal_request"
    TYPE_CHOICES = [
        (TYPE_REQUEST_SUBMITTED, "Request submitted"),
        (TYPE_REQUEST_CLARIFICATION, "Request clarification"),
        (TYPE_REQUEST_REPLY, "Request reply"),
        (TYPE_REQUEST_APPROVED, "Request approved"),
        (TYPE_REQUEST_DENIED, "Request denied"),
        (TYPE_SUBSCRIPTION_RENEWAL, "Subscription renewal"),
        (TYPE_RENEWAL_REQUEST, "Renewal request"),
    ]

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=40, choices=TYPE_CHOICES)
    title = models.CharField(max_length=180)
    body = models.TextField(blank=True)
    action_label = models.CharField(max_length=80, blank=True)
    action_url = models.CharField(max_length=255, blank=True)
    dedupe_key = models.CharField(max_length=160, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    related_request = models.ForeignKey(
        "requests.Request",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="accounts_notification_recipient_dedupe_key",
            )
        ]

    def __str__(self):
        return f"{self.get_notification_type_display()} for {self.recipient_id}"

    @property
    def is_unread(self):
        return self.read_at is None


@receiver(post_save, sender=User)
def create_employee_profile(sender, instance, created, **kwargs):
    if created:
        EmployeeProfile.objects.create(user=instance)
        NotificationPreference.objects.create(user=instance)
