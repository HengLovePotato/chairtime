from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class StaffAdmin(UserAdmin):
    list_display = ("display_name", "email", "role", "takes_bookings", "is_active")
    list_filter = ("role", "takes_bookings", "is_active")
    fieldsets = (
        *(UserAdmin.fieldsets or ()),
        ("Salon", {"fields": ("display_name", "role", "takes_bookings", "color", "bio")}),
    )
