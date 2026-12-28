from django.contrib import admin

from .models import (
    Appointment,
    AppointmentEvent,
    Client,
    SalonSettings,
    Service,
    StaffService,
    TimeOff,
    WorkingHours,
)

admin.site.register([SalonSettings, StaffService, WorkingHours, TimeOff])


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "duration_minutes", "buffer_minutes", "price", "is_active")


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("first_name", "last_name", "email", "phone")
    search_fields = ("first_name", "last_name", "email", "phone")


class EventInline(admin.TabularInline):
    model = AppointmentEvent
    extra = 0
    readonly_fields = ("kind", "from_status", "to_status", "actor_label", "detail", "at")
    can_delete = False


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "client", "service", "staff", "status", "source")
    list_filter = ("status", "source", "staff")
    inlines = (EventInline,)
