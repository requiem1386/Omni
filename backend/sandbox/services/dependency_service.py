import json
import subprocess
import sys
import uuid

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


class SandboxDependencyService:
    DISTRO = "Debian13"
    HELPER = "/usr/local/bin/omniai-sandbox-helper.py"
    ROOT = "/opt/omniai-sandbox/dependencies"

    MAX_REQUIREMENTS_BYTES = 32 * 1024
    MAX_REQUIREMENTS_LINES = 100
    MAX_REQUIREMENT_LENGTH = 512

    STANDARD_LIBRARY_REQUIREMENTS = {
        canonicalize_name(name)
        for name in sys.stdlib_module_names
    } | {
        "tkinter",
    }

    def __init__(self, distro=None):
        self.distro = distro or self.DISTRO

    def create_dependencies(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("create-deps", job_id)

        if result.get("created") is not True:
            raise RuntimeError("DEPENDENCY_CREATION_FAILED")

        return f"{self.ROOT}/{job_id}"

    def install_requirements(self, job_id, workspace_path):
        """
        Install validated requirements into a dedicated per-job directory.
        This preparation container is the only phase allowed network access.
        """
        job_id = self._validate_job_id(job_id)

        from pathlib import PurePosixPath
        expected_workspace = PurePosixPath(
            f"/opt/omniai-sandbox/jobs/{job_id}"
        )
        if (
            not isinstance(workspace_path, str)
            or PurePosixPath(workspace_path) != expected_workspace
        ):
            raise ValueError("INVALID_DEPENDENCY_WORKSPACE")

        from .file_service import SandboxFileService

        file_service = SandboxFileService(str(expected_workspace))
        requirements_text = file_service.read_file("requirements.txt")

        if not isinstance(requirements_text, str):
            raise ValueError("REQUIREMENTS_FILE_MUST_BE_TEXT")

        requirements = self.validate_requirements(requirements_text)
        if not requirements:
            return None

        # Never reuse a partially installed or stale dependency directory.
        if self.dependencies_exist(job_id):
            self.delete_dependencies(job_id)

        dependency_path = self.create_dependencies(job_id)

        docker_prefix = [
            "wsl", "-d", self.distro, "--", "docker"
        ]
        container_name = f"omniai-deps-{uuid.uuid4().hex[:20]}"

        command = [
            *docker_prefix,
            "run",
            "--rm",
            "--name", container_name,
            "--network", "bridge",
            "--memory", "768m",
            "--memory-swap", "768m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--tmpfs", "/tmp:rw,nosuid,size=128m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user", "65532:65532",
            "--workdir", "/workspace",
            "--mount",
            f"type=bind,source={workspace_path},target=/workspace,readonly",
            "--mount",
            f"type=bind,source={dependency_path},target=/deps",
            "--env", "PIP_DISABLE_PIP_VERSION_CHECK=1",
            "omniai-python:3.14-pip",
            "python3", "-c",
            (
                "import pathlib,subprocess,sys; "
                "p=pathlib.Path('/tmp/omniai-validated-requirements.txt'); "
                "p.write_text(sys.stdin.read(),encoding='utf-8'); "
                "r=subprocess.run([sys.executable,'-m','pip','install',"
                "'--no-cache-dir','--disable-pip-version-check',"
                "'--retries','1','--timeout','20','--target','/deps',"
                "'-r',str(p)],check=False); "
                "raise SystemExit(r.returncode)"
            ),
        ]

        try:
            image_check = subprocess.run(
                [
                    *docker_prefix,
                    "image", "inspect", "omniai-python:3.14-pip",
                    "--format", "{{.Id}}",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            if image_check.returncode != 0:
                raise RuntimeError("DEPENDENCY_IMAGE_NOT_AVAILABLE")

            process = subprocess.run(
                command,
                input="\n".join(requirements) + "\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                check=False,
            )

            if process.returncode != 0:
                details = (process.stderr or process.stdout or "")[-4000:]
                raise RuntimeError(
                    "DEPENDENCY_INSTALLATION_FAILED: " + details
                )

            return dependency_path

        except subprocess.TimeoutExpired as exc:
            try:
                subprocess.run(
                    [*docker_prefix, "kill", container_name],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
            except (subprocess.SubprocessError, OSError):
                pass

            try:
                if self.dependencies_exist(job_id):
                    self.delete_dependencies(job_id)
            except Exception:
                pass

            raise RuntimeError("DEPENDENCY_INSTALLATION_TIMEOUT") from exc

        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError("DEPENDENCY_INSTALLATION_PROCESS_ERROR") from exc

        except Exception:
            if self.dependencies_exist(job_id):
                self.delete_dependencies(job_id)
            raise

    def dependencies_exist(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("exists-deps", job_id)
        return result.get("exists") is True

    def delete_dependencies(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("delete-deps", job_id)
        return result.get("deleted") is True

    @classmethod
    def validate_requirements(cls, content):
        if not isinstance(content, str):
            raise ValueError("REQUIREMENTS_MUST_BE_TEXT")

        encoded = content.encode("utf-8")
        if len(encoded) > cls.MAX_REQUIREMENTS_BYTES:
            raise ValueError("REQUIREMENTS_FILE_TOO_LARGE")

        parsed = []
        seen = set()

        lines = content.splitlines()
        if len(lines) > cls.MAX_REQUIREMENTS_LINES:
            raise ValueError("TOO_MANY_REQUIREMENTS")

        for line_number, raw_line in enumerate(lines, start=1):
            line = raw_line.strip()

            if not line or line.startswith("#"):
                continue

            if len(line) > cls.MAX_REQUIREMENT_LENGTH:
                raise ValueError(f"REQUIREMENT_LINE_TOO_LONG:{line_number}")

            if line.startswith(("-", "/", ".", "\\", "git+", "http:", "https:")):
                raise ValueError(f"UNSAFE_REQUIREMENT_DIRECTIVE:{line_number}")

            if any(char in line for char in ("\x00", "\r", "\n")):
                raise ValueError(f"INVALID_REQUIREMENT_LINE:{line_number}")

            try:
                requirement = Requirement(line)
            except Exception as exc:
                raise ValueError(f"INVALID_REQUIREMENT:{line_number}") from exc

            if requirement.url is not None:
                raise ValueError(f"DIRECT_URL_NOT_ALLOWED:{line_number}")

            normalized = canonicalize_name(requirement.name)

            # Python standard-library modules must never be installed with pip.
            if normalized in cls.STANDARD_LIBRARY_REQUIREMENTS:
                continue

            if normalized in seen:
                raise ValueError(f"DUPLICATE_REQUIREMENT:{line_number}")

            seen.add(normalized)
            parsed.append(str(requirement))

        return parsed

    def _execute(self, operation, job_id):
        if operation not in {"create-deps", "exists-deps", "delete-deps"}:
            raise ValueError("INVALID_DEPENDENCY_OPERATION")

        command = [
            "wsl",
            "-d", self.distro,
            "-u", "root",
            "--",
            "python3",
            self.HELPER,
            operation,
            job_id,
        ]

        try:
            process = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("DEPENDENCY_OPERATION_TIMEOUT") from exc
        except FileNotFoundError as exc:
            raise RuntimeError("WSL_EXECUTABLE_NOT_FOUND") from exc
        except OSError as exc:
            raise RuntimeError("DEPENDENCY_PROCESS_ERROR") from exc

        if process.returncode != 0:
            message = process.stderr.strip()[:2000]
            raise RuntimeError(f"DEPENDENCY_OPERATION_FAILED: {message}")

        try:
            result = json.loads(process.stdout)
        except (json.JSONDecodeError, TypeError) as exc:
            raise RuntimeError("INVALID_HELPER_RESPONSE") from exc

        if not isinstance(result, dict) or "error" in result:
            raise RuntimeError("INVALID_HELPER_RESULT")

        return result

    @staticmethod
    def _validate_job_id(job_id):
        try:
            return str(uuid.UUID(str(job_id)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("INVALID_SANDBOX_JOB_ID") from exc
