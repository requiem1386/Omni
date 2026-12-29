
from django.contrib import admin

from .models import Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "user",
        "agent_type",
        "status",
        "priority",
        "scheduled_at",
        "created_at",
    )

    list_filter = (
        "status",
        "priority",
        "agent_type",
        "created_at",
    )

    search_fields = (
        "title",
        "description",
        "user__username",
        "user__email",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
        "started_at",
        "completed_at",
    )

    ordering = ("-created_at",)

    list_per_page = 25
