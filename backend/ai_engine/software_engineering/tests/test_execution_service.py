from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from projects.services.workspace_service import WorkspaceService
from sandbox.models import SandboxJob
from ai_engine.software_engineering.execution_service import (
    CodingExecutionService,
)

User = get_user_model()


class CodingExecutionProviderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="provider-test-user",
            email="provider-test@example.com",
            password="test-password-123",
        )
        self.project = WorkspaceService.create_project(
            self.user,
            "Provider Routing Test",
        )

        self.context = SimpleNamespace(
            project_id=str(self.project.id),
            project_name=self.project.name,
            description="Provider routing test",
            detected_languages=["Python"],
            detected_frameworks=[],
            project_structure=[],
            relevant_files=[],
        )

        self.generation = {
            "files": [
                {"path": "main.py", "content": "print('hello')"}
            ],
            "target": {
                "runtime": "python",
                "platform": "desktop",
                "language": "Python",
                "framework": "none",
            },
            "entrypoint": "main.py",
            "run_args": [],
            "stdin": "",
            "summary": "Provider routing test project",
        }

    def run_execution_and_get_provider(self, explicit_provider=None):
        job = SandboxJob.objects.create(
            project=self.project,
            created_by=self.user,
            instruction="Create a Python application",
            mode=SandboxJob.Mode.AUTONOMOUS,
        )

        generator = Mock()
        generator.generate_staged.return_value = self.generation

        with (
            patch(
                "ai_engine.software_engineering.execution_service."
                "ProjectContextBuilder"
            ) as context_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "CodeGenerationService"
            ) as generator_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxWorkspaceService"
            ) as workspace_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxArtifactService"
            ) as artifact_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxFileService"
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxJobService.create_job",
                return_value=job,
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxJobService.set_execution_spec_internal"
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "execute_sandbox_job.delay"
            ),
        ):
            context_class.return_value.build.return_value = self.context
            generator_class.return_value = generator
            workspace_class.return_value.create_workspace = Mock()
            artifact_class.return_value.create_zip.return_value = {
                "path": "/tmp/provider-test.zip",
                "name": "provider-test.zip",
            }

            service = CodingExecutionService()
            service.execute(
                user=self.user,
                project_id=self.project.id,
                goal="Create a Python application",
                provider_name=explicit_provider,
            )

        return generator.generate_staged.call_args.kwargs["provider_name"]

    def test_normal_python_request_does_not_request_windows_exe(self):
        self.assertFalse(
            CodingExecutionService._requests_windows_exe(
                "Create a Python application"
            )
        )

    def test_desktop_request_does_not_imply_windows_exe(self):
        self.assertFalse(
            CodingExecutionService._requests_windows_exe(
                "Create a desktop application"
            )
        )

    def test_explicit_exe_request_is_detected(self):
        self.assertTrue(
            CodingExecutionService._requests_windows_exe(
                "Build a Windows EXE for this Python application"
            )
        )

    def test_windows_installer_request_is_detected(self):
        self.assertTrue(
            CodingExecutionService._requests_windows_exe(
                "Create a Windows installer for this application"
            )
        )

    def test_installer_without_windows_target_is_not_assumed_windows(self):
        self.assertFalse(
            CodingExecutionService._requests_windows_exe(
                "Create an installer for this application"
            )
        )

    @override_settings(CODING_AGENT_LLM_PROVIDER="zai")
    def test_default_provider_is_zai(self):
        selected = self.run_execution_and_get_provider()
        self.assertEqual(selected, "zai")

    @override_settings(CODING_AGENT_LLM_PROVIDER="zai")
    def test_explicit_user_provider_is_preserved(self):
        selected = self.run_execution_and_get_provider(
            explicit_provider="cloudflare"
        )
        self.assertEqual(selected, "cloudflare")

class CodingExecutionBuildIntegrationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="build-integration-user",
            email="build-integration@example.com",
            password="test-password-123",
        )
        self.project = WorkspaceService.create_project(
            self.user,
            "Build Integration Test",
        )

        self.context = SimpleNamespace(
            project_id=str(self.project.id),
            project_name=self.project.name,
            description="Build integration test",
            detected_languages=["Python"],
            detected_frameworks=[],
            project_structure=[],
            relevant_files=[],
        )

    def run_build_request(
        self,
        *,
        goal,
        language="Python",
        runtime="python",
        build_plan=None,
        installer_plan=None,
        build_command=None,
    ):
        entrypoint = "main.py" if runtime == "python" else "main.js"

        generation = {
            "files": [
                {"path": entrypoint, "content": "print('hello')"}
            ],
            "target": {
                "runtime": runtime,
                "platform": "desktop",
                "language": language,
                "framework": "none",
            },
            "entrypoint": entrypoint,
            "run_args": [],
            "stdin": "",
            "summary": "Build integration test",
            "build_command": build_command,
        }

        job = SandboxJob.objects.create(
            project=self.project,
            created_by=self.user,
            instruction=goal,
            mode=SandboxJob.Mode.AUTONOMOUS,
        )

        with (
            patch(
                "ai_engine.software_engineering.execution_service."
                "ProjectContextBuilder"
            ) as context_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "CodeGenerationService"
            ) as generator_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxWorkspaceService"
            ) as workspace_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxArtifactService"
            ) as artifact_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxFileService"
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "ProjectWorkspaceSync"
            ) as snapshot_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "BuildEngine"
            ) as build_engine_class,
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxJobService.create_job",
                return_value=job,
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "SandboxJobService.set_execution_spec_internal"
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "execute_sandbox_job.delay"
            ),
            patch(
                "ai_engine.software_engineering.execution_service."
                "subprocess.run"
            ) as subprocess_run,
        ):
            context_class.return_value.build.return_value = self.context
            generator_class.return_value.generate_staged.return_value = generation

            workspace_class.return_value.create_workspace = Mock()
            artifact_class.return_value.create_zip.return_value = {
                "path": "/tmp/build-integration.zip",
                "name": "build-integration.zip",
                "format": "zip",
            }

            snapshot_class.return_value.create_snapshot.return_value = {
                "snapshot_id": "integration-snapshot",
                "snapshot_path": "/tmp/integration-snapshot",
                "file_count": 1,
            }

            subprocess_run.return_value.stdout = "/tmp/integration-snapshot\n"
            subprocess_run.return_value.returncode = 0

            if build_plan is not None:
                build_engine_class.return_value.create_windows_exe_plan.return_value = (
                    build_plan
                )

            if installer_plan is not None:
                build_engine_class.return_value.create_windows_installer_plan.return_value = (
                    installer_plan
                )

            service = CodingExecutionService()
            response = service.execute(
                user=self.user,
                project_id=self.project.id,
                goal=goal,
            )

        job.refresh_from_db()
        return response, job, build_engine_class.return_value

    def test_python_exe_request_preserves_zip_when_windows_worker_unavailable(self):
        response, job, build_engine = self.run_build_request(
            goal="Build a Windows EXE for this Python application",
            build_plan={
                "language": "python",
                "platform": "windows",
                "target": "exe",
                "available": False,
                "commands": [],
                "output": "dist/OmniAIApp.exe",
                "reason": "Windows build worker is unavailable.",
                "execution_enabled": False,
            },
        )

        build = job.result["build"]

        self.assertEqual(build["status"], "unavailable")
        self.assertFalse(build["available"])
        self.assertFalse(build["execution_enabled"])
        self.assertEqual(
            build["error"],
            "Windows build worker is unavailable.",
        )
        self.assertEqual(response["artifact"]["format"], "zip")
        self.assertEqual(response["build"]["status"], "unavailable")
        self.assertTrue(response["execution_enabled"])
        build_engine.create_windows_exe_plan.assert_called_once()

    def test_non_python_windows_exe_request_is_rejected_without_build_plan(self):
        response, job, build_engine = self.run_build_request(
            goal="Build a Windows EXE for this JavaScript application",
            language="JavaScript",
            runtime="node",
        )

        build = job.result["build"]

        self.assertEqual(build["status"], "unsupported_language")
        self.assertFalse(build["available"])
        self.assertFalse(build["execution_enabled"])
        self.assertIn("only for Python", build["error"])
        self.assertEqual(response["artifact"]["format"], "zip")
        build_engine.create_windows_exe_plan.assert_not_called()

    def test_available_build_plan_never_enables_windows_execution(self):
        response, job, build_engine = self.run_build_request(
            goal="Build a Windows EXE for this Python application",
            build_plan={
                "language": "python",
                "platform": "windows",
                "target": "exe",
                "available": True,
                "commands": [["python", "-m", "PyInstaller"]],
                "output": "dist/OmniAIApp.exe",
                "reason": "",
                "execution_enabled": False,
            },
        )

        build = job.result["build"]

        self.assertEqual(build["status"], "plan_ready")
        self.assertTrue(build["available"])
        self.assertFalse(build["execution_enabled"])
        self.assertFalse(build["plan"]["execution_enabled"])
        self.assertEqual(response["build"]["status"], "plan_ready")
        self.assertTrue(response["execution_enabled"])
        build_engine.create_windows_exe_plan.assert_called_once()

    def test_windows_installer_request_saves_separate_safe_metadata(self):
        response, job, build_engine = self.run_build_request(
            goal="Build a Windows installer for this Python application",
            build_plan={
                "language": "python",
                "platform": "windows",
                "target": "exe",
                "available": False,
                "commands": [],
                "output": "dist/OmniAIApp.exe",
                "reason": "Windows build worker is unavailable.",
                "execution_enabled": False,
            },
            installer_plan={
                "language": "python",
                "platform": "windows",
                "target": "installer",
                "available": False,
                "commands": [],
                "output": "dist/OmniAISetup.exe",
                "reason": "Windows installer worker is unavailable.",
                "execution_enabled": False,
            },
        )

        installer = job.result["installer"]

        self.assertEqual(installer["status"], "unavailable")
        self.assertEqual(installer["target"], "windows_installer")
        self.assertFalse(installer["available"])
        self.assertFalse(installer["execution_enabled"])
        self.assertTrue(installer["requires_windows_exe_build"])
        self.assertEqual(installer["exe_build_status"], "unavailable")
        self.assertEqual(
            installer["error"],
            "A Windows EXE build plan must be available first. "
            "Windows build worker is unavailable.",
        )
        self.assertEqual(response["installer"], installer)
        self.assertEqual(response["installer"]["status"], "unavailable")
        self.assertFalse(response["installer"]["execution_enabled"])
        self.assertEqual(response["artifact"]["format"], "zip")
        build_engine.create_windows_exe_plan.assert_called_once()
        build_engine.create_windows_installer_plan.assert_called_once()

    def test_model_build_command_is_ignored(self):
        response, job, _ = self.run_build_request(
            goal="Build a Windows EXE for this Python application",
            build_plan={
                "language": "python",
                "platform": "windows",
                "target": "exe",
                "available": False,
                "commands": [],
                "output": "",
                "reason": "Windows build worker is unavailable.",
                "execution_enabled": False,
            },
            build_command="malicious-model-generated-command",
        )

        self.assertTrue(job.result["build"]["model_command_ignored"])
        self.assertFalse(job.result["build"]["execution_enabled"])
        self.assertEqual(response["artifact"]["format"], "zip")

