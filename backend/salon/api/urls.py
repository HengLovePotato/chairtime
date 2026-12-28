from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter(trailing_slash=False)
router.register("services", views.ServiceViewSet, basename="service")
router.register("staff", views.StaffViewSet, basename="staff")
router.register("time-off", views.TimeOffViewSet, basename="time-off")
router.register("clients", views.ClientViewSet, basename="client")
router.register("appointments", views.AppointmentViewSet, basename="appointment")

urlpatterns = [
    path("auth/csrf", views.csrf, name="api-csrf"),
    path("auth/login", views.LoginView.as_view(), name="api-login"),
    path("auth/logout", views.LogoutView.as_view(), name="api-logout"),
    path("auth/me", views.MeView.as_view(), name="api-me"),
    path("settings", views.SettingsView.as_view(), name="api-settings"),
    path("availability", views.availability, name="api-availability"),
    path("due-back", views.due_back, name="api-due-back"),
    path("reports/team", views.team_report, name="api-team-report"),
    path("public/salon", views.public_salon, name="api-public-salon"),
    path("public/availability", views.public_availability, name="api-public-availability"),
    path("public/bookings", views.PublicBookingView.as_view(), name="api-public-book"),
    path("public/bookings/<str:token>", views.PublicManageView.as_view(), name="api-public-manage"),
    path("public/bookings/<str:token>/cancel", views.public_cancel, name="api-public-cancel"),
    path(
        "public/bookings/<str:token>/reschedule",
        views.public_reschedule,
        name="api-public-reschedule",
    ),
    path("", include(router.urls)),
]
