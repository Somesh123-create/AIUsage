from django.contrib import admin

from .models import Request, RequestedUser, RequestMessage


class RequestedUserInline(admin.TabularInline):
    model = RequestedUser
    extra = 0


class RequestMessageInline(admin.TabularInline):
    model = RequestMessage
    extra = 0


@admin.register(Request)
class RequestAdmin(admin.ModelAdmin):
    list_display = ("id", "requester", "tool_platform", "plan", "license_count", "status", "created_at")
    list_filter = ("status", "tool_platform", "plan")
    search_fields = ("requester__username", "tool_platform", "plan", "requested_user_emails")
    inlines = [RequestedUserInline, RequestMessageInline]
