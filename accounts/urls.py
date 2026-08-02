from django.urls import path
from .views import (
    AzureCallbackView,
    AzureLoginView,
    LogoutView,
    NotificationMarkAllReadView,
    NotificationReadView,
    ProfileView,
    RoleLoginView,
    UsersView,
)

app_name = "accounts"

urlpatterns = [
    path("login/", RoleLoginView.as_view(), name="login"),
    path("azure/login/", AzureLoginView.as_view(), name="azure_login"),
    path("azure/callback/", AzureCallbackView.as_view(), name="azure_callback"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("profile/", ProfileView.as_view(), name="profile"),
    path("notifications/mark-all-read/", NotificationMarkAllReadView.as_view(), name="notifications_mark_all_read"),
    path("notifications/<int:pk>/read/", NotificationReadView.as_view(), name="notification_read"),
    path("users/", UsersView.as_view(), name="users"),
]
