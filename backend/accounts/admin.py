from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, DeviceSession


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = (
        "username",
        "email",
        "display_name",
        "is_staff",
        "is_active",
        "created_at",
    )

    search_fields = (
        "username",
        "email",
        "display_name",
    )

    ordering = ("-created_at",)

    fieldsets = UserAdmin.fieldsets + (
        (
            "Omni AI Information",
            {
                "fields": (
                    "display_name",
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )


@admin.register(DeviceSession)
class DeviceSessionAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "device_name",
        "device_type",
        "browser",
        "ip_address",
        "is_active",
        "created_at",
        "last_activity",
    )

    list_filter = (
        "is_active",
        "device_type",
        "created_at",
    )

    search_fields = (
        "user__username",
        "device_name",
        "browser",
        "ip_address",
    )

    readonly_fields = (
        "session_id",
        "created_at",
        "last_activity",
    )

    ordering = ("-last_activity",)
