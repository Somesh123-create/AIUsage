from django.contrib import admin

from .models import Meeting


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ("title", "request", "organizer", "start_datetime", "duration_minutes", "join_url")
    search_fields = ("title", "request__id", "organizer__username")
