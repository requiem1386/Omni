from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from sandbox.services.artifact_service import SandboxArtifactService


class SandboxArtifactWindowsArtifactTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.service = SandboxArtifactService()
        self.service.artifact_root = Path(self.temp.name)
        self.job_id = str(uuid4())

    def test_save_windows_exe_artifact(self):
        source = Path(self.temp.name) / "OmniAIApp.exe"
        source.write_bytes(b"trusted-test-exe")

        result = self.service.save_windows_artifact(
            self.job_id, source, "windows_exe"
        )

        self.assertEqual(result["format"], "windows_exe")
        self.assertTrue(Path(result["path"]).is_file())
        self.assertEqual(Path(result["path"]).read_bytes(), b"trusted-test-exe")

    def test_save_windows_installer_artifact(self):
        source = Path(self.temp.name) / "OmniAISetup.exe"
        source.write_bytes(b"trusted-test-installer")

        result = self.service.save_windows_artifact(
            self.job_id, source, "windows_installer"
        )

        self.assertEqual(result["format"], "windows_installer")
        self.assertTrue(Path(result["path"]).is_file())

    def test_rejects_unsupported_artifact_type(self):
        source = Path(self.temp.name) / "bad.exe"
        source.write_bytes(b"test")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, source, "windows_bat"
            )

    def test_rejects_non_exe_source(self):
        source = Path(self.temp.name) / "payload.txt"
        source.write_text("test", encoding="utf-8")

        with self.assertRaises(ValueError):
            self.service.save_windows_artifact(
                self.job_id, source, "windows_exe"
            )
