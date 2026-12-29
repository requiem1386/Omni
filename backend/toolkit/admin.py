
from django.contrib import admin

from .models import Tool, ToolPermission, ToolExecutionLog


@admin.register(Tool)
class ToolAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "display_name",
        "category",
        "risk_level",
        "is_enabled",
        "requires_confirmation",
        "created_at",
    )

    list_filter = (
        "category",
        "risk_level",
        "is_enabled",
        "requires_confirmation",
    )

    search_fields = (
        "name",
        "display_name",
        "description",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )


@admin.register(ToolPermission)
class ToolPermissionAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "tool",
        "permission",
        "created_at",
    )

    list_filter = (
        "permission",
        "tool__category",
    )

    search_fields = (
        "user__username",
        "tool__name",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )


@admin.register(ToolExecutionLog)
class ToolExecutionLogAdmin(admin.ModelAdmin):
    list_display = (
        "tool",
        "user",
        "status",
        "execution_time_ms",
        "created_at",
    )

    list_filter = (
        "status",
        "tool__category",
        "created_at",
    )

    search_fields = (
        "tool__name",
        "user__username",
        "error_message",
    )

    readonly_fields = (
        "id",
        "user",
        "tool",
        "status",
        "input_data",
        "output_data",
        "error_message",
        "execution_time_ms",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
