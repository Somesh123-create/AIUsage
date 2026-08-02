from django.contrib import admin

from .models import EmployeeProfile


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "employee_id",
        "business_group",
        "business_unit",
        "group_team",
        "access_role_source",
        "azure_upn",
        "azure_last_synced_at",
    )
    search_fields = (
        "user__username",
        "user__email",
        "employee_id",
        "business_group",
        "business_unit",
        "group_team",
        "azure_upn",
        "azure_display_name",
        "azure_object_id",
    )
