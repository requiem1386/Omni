import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from projects.models import Project, Workspace
from projects.services.filesystem_service import (
    WorkspaceFileSystem,
    WorkspacePathError,
)
from projects.services.workspace_service import WorkspaceService


User = get_user_model()


class WorkspaceServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="workspace-user",
            email="workspace@example.com",
            password="test-password-123",
        )

    def test_workspace_is_created_once_per_user(self):
        first = WorkspaceService.get_or_create_workspace(self.user)
        second = WorkspaceService.get_or_create_workspace(self.user)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Workspace.objects.filter(user=self.user).count(), 1)

    def test_project_is_owned_by_users_workspace(self):
        project = WorkspaceService.create_project(self.user, "My Test App")

        self.assertEqual(project.workspace.user, self.user)
        self.assertTrue(project.slug.startswith("my-test-app-"))

    def test_user_cannot_fetch_another_users_project(self):
        other_user = User.objects.create_user(
            username="other-user",
            email="other@example.com",
            password="test-password-123",
        )
        project = WorkspaceService.create_project(other_user, "Private Project")

        with self.assertRaises(Project.DoesNotExist):
            WorkspaceService.get_project_for_user(self.user, project.id)


class WorkspaceFileSystemTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.override = override_settings(BASE_DIR=Path(self.temp_dir.name))
        self.override.enable()

        self.user = User.objects.create_user(
            username="filesystem-user",
            email="filesystem@example.com",
            password="test-password-123",
        )
        self.project = WorkspaceService.create_project(self.user, "Filesystem Test")

    def tearDown(self):
        self.override.disable()
        self.temp_dir.cleanup()

    def test_create_directory_write_and_read_file(self):
        WorkspaceFileSystem.create_directory(self.project, "src")
        result = WorkspaceFileSystem.write_file(
            self.project,
            "src/main.py",
            'print("hello")\n',
        )
        read_result = WorkspaceFileSystem.read_file(self.project, "src/main.py")

        self.assertEqual(result["status"], "success")
        self.assertEqual(read_result["content"], 'print("hello")\n')

    def test_create_file_does_not_overwrite_existing_file(self):
        WorkspaceFileSystem.create_file(self.project, "main.py", "original")

        with self.assertRaises(ValueError):
            WorkspaceFileSystem.create_file(self.project, "main.py", "replacement")

        result = WorkspaceFileSystem.read_file(self.project, "main.py")
        self.assertEqual(result["content"], "original")

    def test_list_directory(self):
        WorkspaceFileSystem.create_directory(self.project, "src")
        WorkspaceFileSystem.write_file(self.project, "README.md", "# Test")

        result = WorkspaceFileSystem.list_directory(self.project)

        names = {item["name"] for item in result["items"]}
        self.assertIn("src", names)
        self.assertIn("README.md", names)

    def test_parent_traversal_is_rejected(self):
        with self.assertRaises(WorkspacePathError):
            WorkspaceFileSystem.write_file(
                self.project,
                "../outside.txt",
                "not allowed",
            )

    def test_absolute_path_is_rejected(self):
        with self.assertRaises(WorkspacePathError):
            WorkspaceFileSystem.read_file(
                self.project,
                "C:\\Windows\\win.ini",
            )

    def test_write_requires_existing_parent_directory(self):
        with self.assertRaises(ValueError):
            WorkspaceFileSystem.write_file(
                self.project,
                "missing/file.txt",
                "content",
            )
