from django.contrib.auth import views as auth_views
from django.urls import path

from . import auth, desk, office, public

urlpatterns = [
    path("login/", auth.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Front desk
    path("", desk.day, name="day"),
    path("appointments/<int:pk>/", desk.appointment, name="appointment"),
    path("appointments/<int:pk>/act/<str:action>/", desk.act, name="appointment-act"),
    path("appointments/<int:pk>/move/", desk.move, name="appointment-move"),
    path("appointments/<int:pk>/move/slots/", desk.move_slots, name="appointment-move-slots"),
    path("book/", desk.book, name="book"),
    path("book/slots/", desk.slots, name="book-slots"),
    path("book/clients/", desk.client_pick, name="client-pick"),
    # Back office
    path("clients/", office.clients, name="clients"),
    path("clients/new/", office.client_form, name="client-new"),
    path("clients/<int:pk>/", office.client_detail, name="client"),
    path("clients/<int:pk>/edit/", office.client_form, name="client-edit"),
    path("clients/<int:pk>/notes/", office.client_notes, name="client-notes"),
    path("due-back/", office.due_back, name="due-back"),
    path("team/", office.team, name="team"),
    path("team/new/", office.team_member, name="team-new"),
    path("team/<int:pk>/", office.team_member, name="team-member"),
    path("team/<int:pk>/hours/", office.team_hours, name="team-hours"),
    path("team/<int:pk>/skills/", office.team_skills, name="team-skills"),
    path("team/<int:pk>/time-off/", office.team_time_off, name="team-time-off"),
    path(
        "team/<int:pk>/time-off/<int:off_id>/delete/",
        office.team_time_off_delete,
        name="team-time-off-delete",
    ),
    path("services/", office.services, name="services"),
    path("services/new/", office.service_form, name="service-new"),
    path("services/<int:pk>/edit/", office.service_form, name="service-edit"),
    path("reports/", office.reports, name="reports"),
    path("settings/", office.settings_view, name="settings"),
    # Public
    path("book-online/", public.online, name="online"),
    path("book-online/slots/", public.online_slots, name="online-slots"),
    path("my-booking/<str:token>/", public.manage, name="manage"),
    path("my-booking/<str:token>/cancel/", public.manage_cancel, name="manage-cancel"),
    path("my-booking/<str:token>/move/", public.manage_move, name="manage-move"),
    path("my-booking/<str:token>/move/slots/", public.manage_slots, name="manage-slots"),
]
