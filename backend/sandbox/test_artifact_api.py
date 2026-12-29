import tempfile
import zipfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from rest_framework.test import APIClient

from projects.models import Project, Workspace
from sandbox.models import SandboxJob
from sandbox.services.artifact_service import SandboxArtifactService


User = get_user_model()


class SandboxArtifactDownloadAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="artifact-api-user",
            email="artifact-api@example.com",
            password="Strong-Test-Password-123!",
        )
        self.other_user = User.objects.create_user(
            username="artifact-api-other",
            email="artifact-api-other@example.com",
            password="Strong-Test-Password-123!",
        )

        self.workspace = Workspace.objects.create(user=self.user)
        self.project = Project.objects.create(
            workspace=self.workspace,
            name="Artifact API Project",
            slug="artifact-api-project",
        )

        self.other_workspace = Workspace.objects.create(
            user=self.other_user,
        )
        self.other_project = Project.objects.create(
            workspace=self.other_workspace,
            name="Other Artifact Project",
            slug="other-artifact-project",
        )

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.settings_override = override_settings(
            BASE_DIR=Path(self.temp_dir.name),
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        self.artifact_root = (
            Path(self.temp_dir.name)
            / "media"
            / "sandbox-artifacts"
        )
        self.artifact_root.mkdir(parents=True)

        self.artifact_name = "artifact-test.zip"
        self.artifact_path = self.artifact_root / self.artifact_name

        with zipfile.ZipFile(self.artifact_path, "w") as archive:
            archive.writestr("main.py", "print('artifact test')")

        self.job = SandboxJob.objects.create(
            project=self.project,
            created_by=self.user,
            status=SandboxJob.Status.SUCCEEDED,
            instruction="Create a test artifact",
            result={
                "artifact": {
                    "name": self.artifact_name,
                    "format": "zip",
                }
            },
        )

        self.url = reverse(
            "sandbox-artifact-download",
            kwargs={"job_id": self.job.pk},
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def test_download_requires_authentication(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 401)

    def test_owner_can_download_valid_zip(self):
        self.authenticate()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertEqual(
            response["Content-Disposition"],
            f'attachment; filename="{self.artifact_name}"',
        )
        self.assertEqual(
            response["X-Content-Type-Options"],
            "nosniff",
        )

        content = b"".join(response.streaming_content)
        self.assertTrue(zipfile.is_zipfile(
            __import__("io").BytesIO(content)
        ))

        with zipfile.ZipFile(__import__("io").BytesIO(content)) as archive:
            self.assertEqual(
                archive.read("main.py"),
                b"print('artifact test')",
            )

    def test_foreign_user_cannot_download_artifact(self):
        self.authenticate(self.other_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_non_terminal_job_has_no_download(self):
        self.job.status = SandboxJob.Status.RUNNING
        self.job.save(update_fields=["status"])
        self.authenticate()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_path_traversal_artifact_name_is_rejected(self):
        self.job.result = {
            "artifact": {
                "name": "../outside.zip",
                "format": "zip",
            }
        }
        self.job.save(update_fields=["result"])
        self.authenticate()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_missing_artifact_file_is_rejected(self):
        self.artifact_path.unlink()
        self.authenticate()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_missing_artifact_metadata_is_rejected(self):
        self.job.result = {}
        self.job.save(update_fields=["result"])
        self.authenticate()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def _create_additional_artifact(self, artifact_type, filename, content):
        path = self.artifact_root / filename
        path.write_bytes(content)

        result = dict(self.job.result or {})
        artifacts = dict(result.get("artifacts") or {})
        artifacts[artifact_type] = {
            "name": filename,
            "format": artifact_type,
        }
        result["artifacts"] = artifacts
        self.job.result = result
        self.job.save(update_fields=["result"])

        return reverse(
            "sandbox-artifact-download-by-type",
            kwargs={
                "job_id": self.job.pk,
                "artifact_type": artifact_type,
            },
        )

    def test_owner_can_download_windows_exe(self):
        url = self._create_additional_artifact(
            "windows_exe",
            "application.exe",
            b"synthetic exe test content",
        )
        self.authenticate()

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/octet-stream",
        )
        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="application.exe"',
        )
        self.assertEqual(
            b"".join(response.streaming_content),
            b"synthetic exe test content",
        )

    def test_owner_can_download_windows_installer(self):
        url = self._create_additional_artifact(
            "windows_installer",
            "setup.exe",
            b"synthetic installer test content",
        )
        self.authenticate()

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/octet-stream",
        )
        self.assertEqual(
            b"".join(response.streaming_content),
            b"synthetic installer test content",
        )

    def test_foreign_user_cannot_download_typed_artifact(self):
        url = self._create_additional_artifact(
            "windows_exe",
            "application.exe",
            b"synthetic exe test content",
        )
        self.authenticate(self.other_user)

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_unknown_artifact_type_is_rejected(self):
        self.authenticate()

        url = reverse(
            "sandbox-artifact-download-by-type",
            kwargs={
                "job_id": self.job.pk,
                "artifact_type": "unknown",
            },
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_typed_artifact_path_traversal_is_rejected(self):
        url = self._create_additional_artifact(
            "windows_exe",
            "../outside.exe",
            b"invalid",
        )
        self.authenticate()

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

class SandboxArtifactServiceTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.settings_override = override_settings(
            BASE_DIR=Path(self.temp_dir.name),
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        self.service = SandboxArtifactService()
        self.job_id = "12345678-1234-5678-1234-567812345678"

        self.source_dir = Path(self.temp_dir.name) / "source"
        self.source_dir.mkdir()

    def create_source(self, name="application.exe", content=b"synthetic exe"):
        path = self.source_dir / name
        path.write_bytes(content)
        return path

    def test_save_windows_exe(self):
        content = b"MZ synthetic executable content"
        source = self.create_source(content=content)

        result = self.service.save_windows_artifact(
            self.job_id,
            source,
            "windows_exe",
        )

        destination = Path(result["path"])

        self.assertTrue(destination.is_file())
        self.assertEqual(destination.parent, self.service.artifact_root)
        self.assertEqual(destination.suffix, ".exe")
        self.assertEqual(destination.read_bytes(), content)
        self.assertEqual(result["job_id"], self.job_id)
        self.assertEqual(result["format"], "windows_exe")
        self.assertEqual(result["source_size"], len(content))
        self.assertEqual(result["archive_size"], len(content))
        self.assertTrue(result["artifact_id"])

    def test_save_windows_installer(self):
        source = self.create_source(
            "setup.exe",
            b"synthetic installer content",
        )

        result = self.service.save_windows_artifact(
            self.job_id,
            source,
            "windows_installer",
        )

        self.assertEqual(result["format"], "windows_installer")
        self.assertEqual(Path(result["path"]).read_bytes(), source.read_bytes())

    def test_rejects_unknown_artifact_type(self):
        source = self.create_source()

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id,
                source,
                "unknown",
            )

    def test_rejects_non_exe_extension(self):
        source = self.create_source("application.zip")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id,
                source,
                "windows_exe",
            )

    def test_rejects_empty_file(self):
        source = self.create_source(content=b"")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id,
                source,
                "windows_exe",
            )

    def test_rejects_oversized_file(self):
        from unittest.mock import patch

        source = self.create_source(content=b"12345")

        with patch.object(
            SandboxArtifactService,
            "MAX_ARCHIVE_SIZE",
            4,
        ):
            with self.assertRaises(ValueError):
                self.service.save_windows_artifact(
                    self.job_id,
                    source,
                    "windows_exe",
                )

    def test_rejects_invalid_job_id(self):
        source = self.create_source()

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                "invalid-job-id",
                source,
                "windows_exe",
            )

    def test_rejects_missing_source(self):
        source = self.source_dir / "missing.exe"

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id,
                source,
                "windows_exe",
            )

from pathlib import Path
import tempfile
from unittest.mock import patch

from django.test import TestCase, override_settings

from sandbox.services.artifact_service import SandboxArtifactService


class SandboxArtifactStorageTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.settings_override = override_settings(
            BASE_DIR=Path(self.temp_dir.name),
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        self.service = SandboxArtifactService()
        self.job_id = "12345678-1234-5678-1234-567812345678"
        self.source = Path(self.temp_dir.name) / "sample.exe"

    def test_saves_windows_exe_and_installer(self):
        content = b"synthetic windows executable"
        self.source.write_bytes(content)

        for artifact_type in ("windows_exe", "windows_installer"):
            with self.subTest(artifact_type=artifact_type):
                result = self.service.save_windows_artifact(
                    self.job_id,
                    self.source,
                    artifact_type,
                )

                saved_path = Path(result["path"])
                self.assertEqual(saved_path.parent, self.service.artifact_root)
                self.assertTrue(saved_path.is_file())
                self.assertEqual(saved_path.read_bytes(), content)
                self.assertEqual(result["format"], artifact_type)
                self.assertEqual(result["job_id"], self.job_id)
                self.assertEqual(result["source_size"], len(content))
                self.assertEqual(result["archive_size"], len(content))

    def test_rejects_unknown_artifact_type(self):
        self.source.write_bytes(b"content")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, self.source, "unknown"
            )

    def test_rejects_invalid_job_id(self):
        self.source.write_bytes(b"content")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                "invalid-id", self.source, "windows_exe"
            )

    def test_rejects_non_exe_extension(self):
        source = Path(self.temp_dir.name) / "sample.zip"
        source.write_bytes(b"content")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, source, "windows_exe"
            )

    def test_rejects_empty_file(self):
        self.source.write_bytes(b"")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, self.source, "windows_exe"
            )

    def test_rejects_missing_source(self):
        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, self.source, "windows_exe"
            )

    def test_rejects_oversized_file(self):
        self.source.write_bytes(b"12345")

        with patch.object(SandboxArtifactService, "MAX_ARCHIVE_SIZE", 4):
            with self.assertRaises(ValueError):
                self.service.save_windows_artifact(
                    self.job_id, self.source, "windows_exe"
                )
