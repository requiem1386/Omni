from django.db import IntegrityError, transaction
from django.utils.text import slugify

from projects.models import Project, Workspace


class WorkspaceService:
    @staticmethod
    def get_or_create_workspace(user):
        if not getattr(user, "is_authenticated", False):
            raise ValueError("An authenticated user is required.")

        workspace, _ = Workspace.objects.get_or_create(user=user)
        return workspace

    @staticmethod
    def create_project(user, name, description=""):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Project name is required.")

        name = name.strip()
        if len(name) > 120:
            raise ValueError("Project name must be 120 characters or fewer.")

        workspace = WorkspaceService.get_or_create_workspace(user)
        base_slug = slugify(name)[:130] or "project"

        # A short UUID suffix avoids collisions without exposing filesystem paths.
        for _ in range(5):
            import uuid
            slug = f"{base_slug}-{uuid.uuid4().hex[:8]}"
            try:
                with transaction.atomic():
                    project = Project.objects.create(
                        workspace=workspace,
                        name=name,
                        slug=slug,
                        description=description or "",
                    )
                return project
            except IntegrityError:
                continue

        raise RuntimeError("Could not allocate a unique project identifier.")

    @staticmethod
    def get_project_for_user(user, project_id):
        return Project.objects.select_related("workspace").get(
            id=project_id,
            workspace__user=user,
        )

    @staticmethod
    def list_projects(user):
        return Project.objects.filter(
            workspace__user=user
        ).order_by("-updated_at")
