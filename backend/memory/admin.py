from django.contrib import admin
from .models import Memory, MemoryPreference


@admin.register(Memory)
class MemoryAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "user",
        "memory_type",
        "category",
        "importance",
        "is_active",
        "created_at",
    )

    list_filter = (
        "memory_type",
        "is_active",
        "source",
        "created_at",
    )

    search_fields = (
        "title",
        "content",
        "user__username",
        "user__email",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
        "last_accessed_at",
    )

    ordering = ("-importance", "-created_at")
    list_per_page = 25


@admin.register(MemoryPreference)
class MemoryPreferenceAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "auto_capture_enabled",
        "created_at",
        "updated_at",
    )

    list_filter = ("auto_capture_enabled",)
    search_fields = ("user__username", "user__email")
    readonly_fields = ("created_at", "updated_at")