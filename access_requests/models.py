from decimal import Decimal
from django.conf import settings
from django.db import models
from django.urls import reverse

STATUS_CHOICES = [
    ("submitted", "Submitted"),
    ("clarify", "Needs clarification"),
    ("approved", "Approved"),
    ("denied", "Denied"),
]

PURPOSE_CHOICES = [
    ("code", "Code & software development"),
    ("research", "Research"),
    ("writing", "Writing, communication & content creation"),
    ("analysis", "Data analysis & reporting"),
    ("project", "Project management"),
]

AUDIENCE_CHOICES = [
    ("internal", "Internal use only"),
    ("customer", "Customer facing"),
]

DURATION_CHOICES = [
    ("pilot", "Pilot (< 3 mo)"),
    ("long_term", "Long-term"),
]

DATA_SENSITIVITY_CHOICES = [
    ("public", "Public information only"),
    ("internal", "Internal, non-sensitive"),
    ("confidential", "Confidential / client data"),
]

BILLING_CHOICES = [
    ("Monthly", "Monthly"),
    ("Annual", "Annual"),
]

PLATFORM_CHOICES = [
    ("Claude", "Claude"),
    ("ChatGPT", "ChatGPT"),
    ("GitHub Copilot", "GitHub Copilot"),
    ("Microsoft Copilot", "Microsoft Copilot"),
    ("Perplexity", "Perplexity"),
]

PLAN_CHOICES = [
    ("Claude Pro", "Claude Pro"),
    ("Claude Team", "Claude Team"),
    ("Claude Max plan - 5x", "Claude Max plan - 5x"),
    ("ChatGPT Business", "ChatGPT Business"),
    ("ChatGPT Plus", "ChatGPT Plus"),
    ("GitHub Copilot Pro", "GitHub Copilot Pro"),
    ("GitHub Copilot Business", "GitHub Copilot Business"),
    ("Microsoft Copilot", "Microsoft Copilot"),
    ("Perplexity Pro", "Perplexity Pro"),
    ("Perplexity Enterprise Pro", "Perplexity Enterprise Pro"),
]

PLAN_PRICING = {
    "Claude Pro": Decimal("20.00"),
    "Claude Team": Decimal("30.00"),
    "Claude Max plan - 5x": Decimal("100.00"),
    "ChatGPT Business": Decimal("20.00"),
    "ChatGPT Plus": Decimal("20.00"),
    "GitHub Copilot Pro": Decimal("10.00"),
    "GitHub Copilot Business": Decimal("19.00"),
    "Microsoft Copilot": Decimal("30.00"),
    "Perplexity Pro": Decimal("20.00"),
    "Perplexity Enterprise Pro": Decimal("40.00"),
}


class Request(models.Model):
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ai_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    employee_id = models.CharField(max_length=50, blank=True)
    business_group = models.CharField(max_length=100, blank=True)
    business_unit = models.CharField(max_length=100, blank=True)
    group_team = models.CharField(max_length=100, blank=True)
    requested_user_emails = models.TextField(blank=True, help_text="One email address per line")
    tool_platform = models.CharField(max_length=50, choices=PLATFORM_CHOICES)
    plan = models.CharField(max_length=80, choices=PLAN_CHOICES)
    subscription_name = models.CharField(max_length=150, blank=True)
    billing_cycle = models.CharField(max_length=20, choices=BILLING_CHOICES, default="Monthly")
    cost_per_license = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.00"))
    license_count = models.PositiveIntegerField(default=1)
    primary_purpose = models.CharField(max_length=80, choices=PURPOSE_CHOICES, blank=True)
    secondary_purpose = models.CharField(max_length=80, choices=PURPOSE_CHOICES, blank=True)
    audience = models.CharField(max_length=20, choices=AUDIENCE_CHOICES, default="internal")
    duration = models.CharField(max_length=20, choices=DURATION_CHOICES, default="pilot")
    business_value = models.TextField(blank=True)
    data_sensitivity = models.CharField(max_length=20, choices=DATA_SENSITIVITY_CHOICES, blank=True)
    additional_security_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="submitted")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_requests",
    )
    decision_comment = models.TextField(blank=True)
    decision_at = models.DateTimeField(null=True, blank=True)
    approver_signature = models.CharField(max_length=150, blank=True)
    approver_confirmed = models.BooleanField(default=False)
    renewal_of = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="renewal_requests",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Request {self.pk} — {self.get_status_display()}"

    def get_absolute_url(self):
        return reverse("requests:detail", args=[str(self.pk)])

    @property
    def display_subscription(self):
        return self.subscription_name or f"{self.tool_platform} — {self.plan}"

    @property
    def users_list(self):
        return [line.strip() for line in self.requested_user_emails.splitlines() if line.strip()]

    @property
    def estimated_monthly_cost(self):
        return self.cost_per_license * Decimal(self.license_count)

    def save(self, *args, **kwargs):
        # Only auto-fill plan pricing when no explicit cost is set.
        if self.plan in PLAN_PRICING and (self.cost_per_license is None or self.cost_per_license == Decimal("0.00")):
            self.cost_per_license = PLAN_PRICING[self.plan]
        if self.requested_user_emails:
            self.license_count = len(self.users_list)
        super().save(*args, **kwargs)

    def recalculate_license_count(self):
        """Sync license_count with the actual number of proposed-user rows."""
        count = self.proposed_users.count()
        if count:
            self.license_count = count
            self.save(update_fields=["license_count"])


class RequestedUser(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="proposed_users")
    name = models.CharField(max_length=150, blank=True)
    email = models.EmailField()
    team = models.CharField(max_length=100, blank=True)
    business_group = models.CharField(max_length=100, blank=True)
    business_unit = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.email


class RequestMessage(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="request_messages")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Message on request {self.request_id} by {self.sender_id}"
