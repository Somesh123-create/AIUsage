from django.urls import path
from . import views

app_name = "teams"

urlpatterns = [
    path("schedule/<int:request_id>/", views.ScheduleTeamsMeetingView.as_view(), name="schedule"),
    path("schedule/<int:request_id>/availability/", views.AttendeeAvailabilityView.as_view(), name="availability"),
]
