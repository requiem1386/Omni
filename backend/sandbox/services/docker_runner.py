import subprocess
import threading
import uuid

from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class SandboxExecutionResult:
    success: bool
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    container_id: str | None
    error: str = ""


class DockerSandboxRunner:
    DEFAULT_IMAGE = "omniai-python:3.14"

    MAX_OUTPUT_BYTES = 64 * 1024
    MAX_TIMEOUT_SECONDS = 1800
    MAX_MEMORY_MB = 4096
    MAX_CPU = 4.0
    MAX_PIDS = 256

    WORKSPACE_ROOT = PurePosixPath("/opt/omniai-sandbox/jobs")

    ALLOWED_IMAGES = {
        "omniai-python:3.14",
        "omniai-python:3.14-pip",
        "python:3.11-slim",
        "node:22-slim",
        "node:20-slim",
        "alpine:latest",
    }

    def __init__(self, distro="Debian13"):
        self.docker_prefix = [
            "wsl", "-d", distro, "--", "docker"
        ]

    def execute(
        self,
        *,
        job_id,
        workspace_path,
        command,
        image=DEFAULT_IMAGE,
        timeout_seconds=300,
        memory_limit_mb=512,
        cpu_limit=1.0,
        pids_limit=64,
        stdin_data=None,
        dependency_path=None,
    ):
        if stdin_data is None:
            stdin_bytes = b""
        elif isinstance(stdin_data, str):
            stdin_bytes = stdin_data.encode("utf-8")
        elif isinstance(stdin_data, bytes):
            stdin_bytes = stdin_data
        else:
            raise ValueError("stdin_data must be text or bytes.")

        if len(stdin_bytes) > 32768:
            raise ValueError("Sandbox input exceeds the 32 KiB limit.")

        self._validate_image(image)
        self._validate_command(command)
        self._validate_limits(
            timeout_seconds,
            memory_limit_mb,
            cpu_limit,
            pids_limit,
        )

        workspace = self._validate_workspace(job_id, workspace_path)
        dependencies = (
            self._validate_dependency_workspace(job_id, dependency_path)
            if dependency_path is not None else None
        )
        container_name = f"omniai-sandbox-{uuid.uuid4().hex[:20]}"

        docker_command = [
            *self.docker_prefix,
            "run",
            "--interactive",
            "--rm",
            "--name", container_name,
            "--network", "none",
            "--memory", f"{memory_limit_mb}m",
            "--memory-swap", f"{memory_limit_mb}m",
            "--cpus", str(float(cpu_limit)),
            "--pids-limit", str(pids_limit),
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user", "65532:65532",
            "--workdir", "/workspace",
            "--mount",
            f"type=bind,source={workspace},target=/workspace",
        ]

        if dependencies is not None:
            docker_command.extend([
                "--mount",
                f"type=bind,source={dependencies},target=/deps,readonly",
                "--env", "PYTHONPATH=/deps",
            ])

        docker_command.extend([
            "--env", "PYTHONDONTWRITEBYTECODE=1",
            image,
            *command,
        ])

        try:
            image_check = subprocess.run(
                [
                    *self.docker_prefix,
                    "image", "inspect", image,
                    "--format", "{{.Id}}",
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )

            if image_check.returncode != 0:
                return self._error_result(
                    "IMAGE_NOT_AVAILABLE",
                    "The requested image is not available locally.",
                )

            process = subprocess.Popen(
                docker_command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )

            stdout_buffer = bytearray()
            stderr_buffer = bytearray()

            stdout_thread = threading.Thread(
                target=self._drain_stream,
                args=(
                    process.stdout,
                    self.MAX_OUTPUT_BYTES,
                    stdout_buffer,
                ),
                daemon=True,
            )

            stderr_thread = threading.Thread(
                target=self._drain_stream,
                args=(
                    process.stderr,
                    self.MAX_OUTPUT_BYTES,
                    stderr_buffer,
                ),
                daemon=True,
            )

            stdout_thread.start()
            stderr_thread.start()

            try:
                if stdin_bytes:
                    process.stdin.write(stdin_bytes)
                    process.stdin.flush()
            except BrokenPipeError:
                pass
            finally:
                if process.stdin and not process.stdin.closed:
                    process.stdin.close()

            timed_out = False

            try:
                process.wait(timeout=timeout_seconds)

            except subprocess.TimeoutExpired:
                timed_out = True
                self._stop_container(container_name)

                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

            stdout_thread.join(timeout=10)
            stderr_thread.join(timeout=10)

            for stream in (process.stdout, process.stderr):
                if stream and not stream.closed:
                    stream.close()

            if stdout_thread.is_alive() or stderr_thread.is_alive():
                return self._error_result(
                    "OUTPUT_READER_STUCK",
                    "Output stream could not be closed safely.",
                )

            stdout = bytes(stdout_buffer).decode(
                "utf-8", errors="replace"
            )
            stderr = bytes(stderr_buffer).decode(
                "utf-8", errors="replace"
            )

            if timed_out:
                return SandboxExecutionResult(
                    success=False,
                    exit_code=None,
                    stdout=stdout,
                    stderr=stderr,
                    timed_out=True,
                    container_id=None,
                    error="Execution timed out.",
                )

            return SandboxExecutionResult(
                success=process.returncode == 0,
                exit_code=process.returncode,
                stdout=stdout,
                stderr=stderr,
                timed_out=False,
                container_id=None,
            )

        except subprocess.TimeoutExpired as exc:
            self._stop_container(container_name)

            return SandboxExecutionResult(
                success=False,
                exit_code=None,
                stdout=self._decode_output(exc.stdout),
                stderr=self._decode_output(exc.stderr),
                timed_out=True,
                container_id=None,
                error="Docker image inspection timed out.",
            )

        except FileNotFoundError:
            return self._error_result(
                "WSL_NOT_FOUND",
                "WSL executable was not found.",
            )

        except (subprocess.SubprocessError, OSError):
            self._stop_container(container_name)

            return self._error_result(
                "DOCKER_EXECUTION_ERROR",
                "Docker execution failed.",
            )

    @staticmethod
    def _drain_stream(stream, limit, buffer):
        try:
            while True:
                chunk = stream.read(8192)

                if not chunk:
                    break

                remaining = limit - len(buffer)

                if remaining > 0:
                    buffer.extend(chunk[:remaining])

        except (OSError, ValueError):
            pass

    def _stop_container(self, container_name):
        try:
            subprocess.run(
                [
                    *self.docker_prefix,
                    "kill",
                    container_name,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=10,
                check=False,
            )
        except (subprocess.SubprocessError, OSError):
            pass

    def _validate_image(self, image):
        if image not in self.ALLOWED_IMAGES:
            raise ValueError("Sandbox image is not allowed.")

    def _validate_command(self, command):
        if (
            not isinstance(command, (list, tuple))
            or not command
            or not all(
                isinstance(item, str) and item
                for item in command
            )
        ):
            raise ValueError(
                "Command must be a non-empty string list."
            )

        if len(command) > 32:
            raise ValueError("Too many command arguments.")

        if sum(len(item) for item in command) > 8192:
            raise ValueError("Command is too long.")

        if any("\x00" in item for item in command):
            raise ValueError("Null bytes are not allowed.")

    def _validate_limits(
        self,
        timeout_seconds,
        memory_limit_mb,
        cpu_limit,
        pids_limit,
    ):
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, int)
            or not 1 <= timeout_seconds <= self.MAX_TIMEOUT_SECONDS
        ):
            raise ValueError("Invalid timeout limit.")

        if (
            isinstance(memory_limit_mb, bool)
            or not isinstance(memory_limit_mb, int)
            or not 64 <= memory_limit_mb <= self.MAX_MEMORY_MB
        ):
            raise ValueError("Invalid memory limit.")

        if isinstance(cpu_limit, bool):
            raise ValueError("Invalid CPU limit.")

        try:
            cpu_limit = float(cpu_limit)
        except (TypeError, ValueError):
            raise ValueError("Invalid CPU limit.")

        if not 0.1 <= cpu_limit <= self.MAX_CPU:
            raise ValueError("Invalid CPU limit.")

        if (
            isinstance(pids_limit, bool)
            or not isinstance(pids_limit, int)
            or not 16 <= pids_limit <= self.MAX_PIDS
        ):
            raise ValueError("Invalid process limit.")

    def _validate_workspace(self, job_id, workspace_path):
        try:
            expected_id = str(uuid.UUID(str(job_id)))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid sandbox job ID.")

        if not isinstance(workspace_path, str) or not workspace_path:
            raise ValueError("Workspace path is required.")

        path = PurePosixPath(workspace_path)

        if (
            not path.is_absolute()
            or path.parent != self.WORKSPACE_ROOT
            or path.name != expected_id
        ):
            raise ValueError(
                "Workspace must be the job's dedicated sandbox directory."
            )

        return str(path)

    def _validate_dependency_workspace(self, job_id, dependency_path):
        try:
            expected_id = str(uuid.UUID(str(job_id)))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid sandbox job ID.")

        if not isinstance(dependency_path, str) or not dependency_path:
            raise ValueError("Dependency path is required.")

        path = PurePosixPath(dependency_path)
        expected_root = PurePosixPath("/opt/omniai-sandbox/dependencies")

        if (
            not path.is_absolute()
            or path.parent != expected_root
            or path.name != expected_id
        ):
            raise ValueError(
                "Dependencies must use the job's dedicated dependency directory."
            )

        return str(path)

    @staticmethod
    def _decode_output(value):
        if value is None:
            return ""

        if isinstance(value, bytes):
            return value[:65536].decode(
                "utf-8", errors="replace"
            )

        return str(value)[:65536]

    @staticmethod
    def _error_result(code, message):
        return SandboxExecutionResult(
            success=False,
            exit_code=None,
            stdout="",
            stderr="",
            timed_out=False,
            container_id=None,
            error=f"{code}: {message}",
        )

