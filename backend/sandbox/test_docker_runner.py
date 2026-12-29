import subprocess
import io
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from sandbox.services.docker_runner import DockerSandboxRunner


class DockerSandboxRunnerStdinTests(SimpleTestCase):

    JOB_ID = "11111111-1111-4111-8111-111111111111"
    WORKSPACE = f"/opt/omniai-sandbox/jobs/{JOB_ID}"

    @patch("sandbox.services.docker_runner.subprocess.Popen")
    @patch("sandbox.services.docker_runner.subprocess.run")
    def test_forwards_multiline_stdin_to_docker(
        self, run_mock, popen_mock
    ):
        runner = DockerSandboxRunner()
        stdin_data = "Parsa\n20\n"

        run_mock.return_value = MagicMock(returncode=0)

        process = MagicMock()
        process.stdout = io.BytesIO(b"")
        process.stderr = io.BytesIO(b"")
        process.stdin = MagicMock()
        process.stdin.closed = False
        process.returncode = 0

        popen_mock.return_value = process

        result = runner.execute(
            job_id=self.JOB_ID,
            workspace_path=self.WORKSPACE,
            command=["python", "main.py"],
            stdin_data=stdin_data,
        )

        command = popen_mock.call_args.args[0]

        # The container root filesystem stays read-only.
        self.assertIn("--read-only", command)

        # Only the isolated job workspace is writable.
        workspace_mounts = [
            argument
            for argument in command
            if isinstance(argument, str)
            and argument.startswith("type=bind,source=")
            and ",target=/workspace" in argument
        ]
        self.assertEqual(
            workspace_mounts,
            [f"type=bind,source={self.WORKSPACE},target=/workspace"],
        )

        self.assertIn("--interactive", command)
        self.assertEqual(
            popen_mock.call_args.kwargs["stdin"],
            subprocess.PIPE,
        )

        process.stdin.write.assert_called_once_with(
            stdin_data.encode("utf-8")
        )
        process.stdin.flush.assert_called_once()
        process.stdin.close.assert_called_once()

        self.assertTrue(result.success)

    def test_rejects_stdin_larger_than_32_kib(self):
        runner = DockerSandboxRunner()

        with self.assertRaises(ValueError):
            runner.execute(
                job_id=self.JOB_ID,
                workspace_path=self.WORKSPACE,
                command=["python", "main.py"],
                stdin_data="A" * 32769,
            )

    def test_rejects_invalid_stdin_type(self):
        runner = DockerSandboxRunner()

        with self.assertRaises(ValueError):
            runner.execute(
                job_id=self.JOB_ID,
                workspace_path=self.WORKSPACE,
                command=["python", "main.py"],
                stdin_data=["Parsa", 20],
            )

