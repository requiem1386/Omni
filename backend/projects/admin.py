from django.contrib import admin

from projects.models import Project, Workspace


class ProjectInline(admin.TabularInline):
    model = Project
    extra = 0
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(Workspace)
class WorkspaceAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "created_at", "updated_at")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = (ProjectInline,)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "workspace", "created_at", "updated_at")
    search_fields = ("name", "slug", "workspace__user__username")
    readonly_fields = ("id", "created_at", "updated_at")
