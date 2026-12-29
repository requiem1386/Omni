import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from projects.services.workspace_service import WorkspaceService

User = get_user_model()


class ProjectAPITests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.override = override_settings(BASE_DIR=Path(self.temp_dir.name))
        self.override.enable()

        self.user = User.objects.create_user(
            username="api-user",
            email="api@example.com",
            password="test-password-123",
        )
        self.other_user = User.objects.create_user(
            username="other-api-user",
            email="other-api@example.com",
            password="test-password-123",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.project = WorkspaceService.create_project(
            self.user,
            "API Test Project",
        )

    def tearDown(self):
        self.client.force_authenticate(user=None)
        self.override.disable()
        self.temp_dir.cleanup()

    def project_url(self):
        return f"/api/projects/{self.project.id}/"

    def files_url(self):
        return f"{self.project_url()}files/"

    def test_anonymous_user_cannot_access_projects(self):
        self.client.force_authenticate(user=None)

        response = self.client.get("/api/projects/")

        self.assertEqual(response.status_code, 401)

    def test_workspace_endpoint_returns_owned_workspace(self):
        response = self.client.get("/api/projects/workspace/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["project_count"], 1)

    def test_user_can_create_and_list_projects(self):
        response = self.client.post(
            "/api/projects/",
            {
                "name": "New Application",
                "description": "Created through API",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "New Application")

        listing = self.client.get("/api/projects/")

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.data), 2)

    def test_user_can_update_project(self):
        response = self.client.patch(
            self.project_url(),
            {"name": "Updated Project"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Updated Project")

    def test_user_can_create_directory_and_write_read_file(self):
        directory_response = self.client.post(
            f"{self.project_url()}files/directory/",
            {"path": "src"},
            format="json",
        )
        self.assertEqual(directory_response.status_code, 201)

        write_response = self.client.put(
            f"{self.project_url()}files/write/",
            {
                "path": "src/main.py",
                "content": 'print("Hello OmniAI")',
            },
            format="json",
        )
        self.assertEqual(write_response.status_code, 200)

        read_response = self.client.post(
            f"{self.project_url()}files/read/",
            {"path": "src/main.py"},
            format="json",
        )

        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(
            read_response.data["content"],
            'print("Hello OmniAI")',
        )

    def test_user_can_create_file_without_overwriting_existing_file(self):
        create_response = self.client.post(
            f"{self.project_url()}files/create/",
            {"path": "main.py", "content": "original"},
            format="json",
        )
        self.assertEqual(create_response.status_code, 201)
        self.assertTrue(create_response.data["created"])

        duplicate_response = self.client.post(
            f"{self.project_url()}files/create/",
            {"path": "main.py", "content": "replacement"},
            format="json",
        )
        self.assertEqual(duplicate_response.status_code, 400)

        read_response = self.client.post(
            f"{self.project_url()}files/read/",
            {"path": "main.py"},
            format="json",
        )
        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(read_response.data["content"], "original")

    def test_create_file_api_rejects_parent_traversal(self):
        response = self.client.post(
            f"{self.project_url()}files/create/",
            {"path": "../outside.txt", "content": "blocked"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_user_can_list_project_files(self):
        self.client.put(
            f"{self.project_url()}files/write/",
            {"path": "README.md", "content": "# OmniAI"},
            format="json",
        )

        response = self.client.get(self.files_url())

        self.assertEqual(response.status_code, 200)
        names = {item["name"] for item in response.data["items"]}
        self.assertIn("README.md", names)

    def test_user_cannot_access_another_users_project(self):
        other_project = WorkspaceService.create_project(
            self.other_user,
            "Private Project",
        )

        response = self.client.get(
            f"/api/projects/{other_project.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_path_traversal_is_rejected_by_api(self):
        response = self.client.put(
            f"{self.project_url()}files/write/",
            {
                "path": "../outside.txt",
                "content": "malicious",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_user_can_delete_owned_project(self):
        response = self.client.delete(self.project_url())

        self.assertEqual(response.status_code, 204)

