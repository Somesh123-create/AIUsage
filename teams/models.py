from django.conf import settings
from django.db import models


class Meeting(models.Model):
    request = models.ForeignKey(
        "requests.Request", on_delete=models.CASCADE, related_name="meetings"
    )
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organized_meetings"
    )
    title = models.CharField(max_length=200)
    agenda = models.TextField(blank=True)
    start_datetime = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    attendee_emails = models.TextField(blank=True, help_text="One email address per line")
    graph_event_id = models.CharField(max_length=200, blank=True)
    join_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_datetime"]

    def __str__(self):
        return f"{self.title} ({self.start_datetime:%Y-%m-%d %H:%M})"

    @property
    def attendees_list(self):
        return [line.strip() for line in self.attendee_emails.splitlines() if line.strip()]

