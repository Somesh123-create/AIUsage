from django.urls import path
from . import views

app_name = "requests"

urlpatterns = [
    path("", views.HomeRedirectView.as_view(), name="home"),
    path("admin/", views.RequestDashboardView.as_view(), name="dashboard"),
    path("employee/", views.EmployeeDashboardView.as_view(), name="employee_dashboard"),
    path("employee/subscriptions/", views.EmployeeSubscriptionsView.as_view(), name="employee_subscriptions"),
    path("new/", views.RequestCreateView.as_view(), name="create"),
    path("<int:pk>/", views.RequestDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.RequestUpdateView.as_view(), name="edit"),
    path("<int:pk>/renew/", views.RequestRenewView.as_view(), name="renew"),
    path("<int:pk>/reply/", views.RequestReplyView.as_view(), name="reply"),
    path("<int:pk>/approve/", views.RequestDecisionView.as_view(action="approve"), name="approve"),
    path("<int:pk>/deny/", views.RequestDecisionView.as_view(action="deny"), name="deny"),
    path("<int:pk>/clarify/", views.RequestDecisionView.as_view(action="clarify"), name="clarify"),
]
