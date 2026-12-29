from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from sandbox.models import SandboxJob
from sandbox.tasks import SandboxJobWorker


class SandboxJobWorkerWorkspaceTests(SimpleTestCase):
    def setUp(self):
        self.worker = SandboxJobWorker()

        self.worker.workspace_service = MagicMock()
        self.worker.runner = MagicMock()
        self.worker.artifact_service = MagicMock()

        self.job = SimpleNamespace(
            id="11111111-1111-4111-8111-111111111111",
            execution_spec={
                "runtime": "alpine",
                "action": "run",
            },
            timeout_seconds=30,
            memory_limit_mb=128,
            cpu_limit=1.0,
            pids_limit=32,
        )

        self.worker.runner.execute.return_value = SimpleNamespace(
            success=True,
            exit_code=0,
            stdout="Sandbox runtime ready",
            stderr="",
            timed_out=False,
            error=None,
        )

        self.worker.artifact_service.create_zip.return_value = {
            "artifact_id": "artifact-test",
            "name": "test.zip",
            "format": "zip",
            "file_count": 1,
            "archive_size": 128,
        }

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_reuses_existing_workspace(self, transition):
        self.worker.workspace_service.workspace_exists.return_value = True

        result = self.worker.execute(self.job)

        self.worker.workspace_service.workspace_exists.assert_called_once_with(
            str(self.job.id)
        )
        self.worker.workspace_service.create_workspace.assert_not_called()
        self.worker.runner.execute.assert_called_once()

        self.assertTrue(result["success"])
        self.assertEqual(
            transition.call_args_list[-1].kwargs["new_status"],
            SandboxJob.Status.SUCCEEDED,
        )

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_creates_workspace_when_missing(self, transition):
        self.worker.workspace_service.workspace_exists.return_value = False

        result = self.worker.execute(self.job)

        self.worker.workspace_service.workspace_exists.assert_called_once_with(
            str(self.job.id)
        )
        self.worker.workspace_service.create_workspace.assert_called_once_with(
            str(self.job.id)
        )

        self.assertTrue(result["success"])

    @patch.object(SandboxJobWorker, "_fail")
    def test_invalid_execution_spec_does_not_touch_workspace(self, fail):
        self.job.execution_spec = None

        result = self.worker.execute(self.job)

        self.worker.workspace_service.workspace_exists.assert_not_called()
        self.worker.workspace_service.create_workspace.assert_not_called()
        self.worker.runner.execute.assert_not_called()

        self.assertFalse(result["success"])
        self.assertEqual(
            result["error_code"],
            "EXECUTION_SPEC_REQUIRED",
        )

        fail.assert_called_once_with(
            str(self.job.id),
            "EXECUTION_SPEC_REQUIRED",
            "Coding Agent has not supplied a valid execution specification.",
        )

class SandboxJobWorkerStdinTests(SandboxJobWorkerWorkspaceTests):

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_forwards_multiline_stdin_to_runner(self, transition):
        self.worker.workspace_service.workspace_exists.return_value = True

        self.job.execution_spec = {
            "runtime": "alpine",
            "action": "run",
            "stdin": "Parsa\n20\n",
        }

        result = self.worker.execute(self.job)

        self.assertTrue(result["success"])

        self.worker.runner.execute.assert_called_once()
        self.assertEqual(
            self.worker.runner.execute.call_args.kwargs["stdin_data"],
            "Parsa\n20\n",
        )

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    @patch.object(SandboxJobWorker, "_fail")
    def test_rejects_stdin_larger_than_32_kib(self, fail, transition):
        self.job.execution_spec = {
            "runtime": "alpine",
            "action": "run",
            "stdin": "A" * 32769,
        }

        result = self.worker.execute(self.job)

        self.assertFalse(result["success"])
        self.assertEqual(result["error_code"], "STDIN_TOO_LARGE")
        self.worker.runner.execute.assert_not_called()

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    @patch.object(SandboxJobWorker, "_fail")
    def test_rejects_non_string_stdin(self, fail, transition):
        self.job.execution_spec = {
            "runtime": "alpine",
            "action": "run",
            "stdin": ["Parsa", 20],
        }

        result = self.worker.execute(self.job)

        self.assertFalse(result["success"])
        self.assertEqual(result["error_code"], "INVALID_STDIN")
        self.worker.runner.execute.assert_not_called()


class SandboxJobWorkerRunArgsTests(SandboxJobWorkerWorkspaceTests):

    @patch("sandbox.tasks.SandboxFileService")
    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_runs_python_package_main_as_module(
        self, transition, file_service_class
    ):
        self.worker.workspace_service.workspace_exists.return_value = True
        file_service_class.return_value.list_files.return_value = [
            {"path": "src/__init__.py", "size": 0},
            {"path": "src/calculator/__init__.py", "size": 0},
            {"path": "src/calculator/__main__.py", "size": 100},
        ]

        self.job.execution_spec = {
            "runtime": "python",
            "action": "run",
            "entrypoint": "src/calculator/__main__.py",
            "run_args": ["10", "+", "5"],
        }

        result = self.worker.execute(self.job)

        self.assertTrue(result["success"])
        file_service_class.assert_called_once_with(
            "/opt/omniai-sandbox/jobs/11111111-1111-4111-8111-111111111111"
        )
        file_service_class.return_value.list_files.assert_called_once_with()
        self.assertEqual(
            self.worker.runner.execute.call_args.kwargs["command"],
            ["python3", "-B", "-m", "src.calculator", "10", "+", "5"],
        )

    @patch.object(SandboxJobWorker, "_fail")
    @patch("sandbox.tasks.SandboxFileService")
    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_rejects_package_with_missing_parent_marker(
        self, transition, file_service_class, fail
    ):
        self.worker.workspace_service.workspace_exists.return_value = True
        file_service_class.return_value.list_files.return_value = [
            {"path": "src/calculator/__init__.py", "size": 0},
            {"path": "src/calculator/__main__.py", "size": 100},
        ]

        self.job.execution_spec = {
            "runtime": "python",
            "action": "run",
            "entrypoint": "src/calculator/__main__.py",
        }

        result = self.worker.execute(self.job)

        self.assertFalse(result["success"])
        self.assertEqual(
            result["error_code"],
            "PACKAGE_MARKER_MISSING",
        )
        self.assertIn("src/__init__.py", result["error"])
        self.worker.runner.execute.assert_not_called()
        fail.assert_called_once()

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_forwards_python_cli_arguments_to_runner(self, transition):
        self.worker.workspace_service.workspace_exists.return_value = True
        self.job.execution_spec = {
            "runtime": "python",
            "action": "run",
            "entrypoint": "main.py",
            "run_args": ["10", "+", "5"],
        }

        result = self.worker.execute(self.job)

        self.assertTrue(result["success"])
        self.assertEqual(
            self.worker.runner.execute.call_args.kwargs["command"],
            ["python3", "-B", "main.py", "10", "+", "5"],
        )

    @patch.object(SandboxJobWorker, "_fail")
    def test_rejects_invalid_run_args_before_runner(self, fail):
        invalid_values = [
            "not-a-list",
            ["x"] * 30,
            ["invalid\x00argument"],
            [""],
        ]

        for invalid_args in invalid_values:
            with self.subTest(run_args=repr(invalid_args)):
                self.worker.runner.reset_mock()
                self.worker.workspace_service.reset_mock()
                fail.reset_mock()

                self.job.execution_spec = {
                    "runtime": "alpine",
                    "action": "run",
                    "run_args": invalid_args,
                }

                result = self.worker.execute(self.job)

                self.assertFalse(result["success"])
                self.assertEqual(result["error_code"], "INVALID_RUN_ARGS")
                self.worker.runner.execute.assert_not_called()
                self.worker.workspace_service.workspace_exists.assert_not_called()
                fail.assert_called_once()

    @patch("sandbox.tasks.SandboxJobService.transition_internal")
    def test_legacy_execution_spec_without_run_args(self, transition):
        self.worker.workspace_service.workspace_exists.return_value = True
        self.job.execution_spec = {
            "runtime": "alpine",
            "action": "run",
        }

        result = self.worker.execute(self.job)

        self.assertTrue(result["success"])
        self.assertEqual(
            self.worker.runner.execute.call_args.kwargs["command"],
            ["sh", "-c", "echo Sandbox runtime ready"],
        )
