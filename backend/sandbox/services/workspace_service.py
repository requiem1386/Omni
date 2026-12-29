import json
import subprocess
import uuid


class SandboxWorkspaceService:
    DISTRO = "Debian13"
    HELPER = "/usr/local/bin/omniai-sandbox-helper.py"

    def __init__(self, distro=None):
        self.distro = distro or self.DISTRO

    def create_workspace(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("create", job_id)

        if result.get("created") is not True:
            raise RuntimeError("WORKSPACE_CREATION_FAILED")

        return f"/opt/omniai-sandbox/jobs/{job_id}"

    def delete_workspace(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("delete", job_id)
        return result.get("deleted") is True

    def workspace_exists(self, job_id):
        job_id = self._validate_job_id(job_id)
        result = self._execute("exists", job_id)
        return result.get("exists") is True

    def _execute(self, operation, job_id):
        if operation not in {"create", "exists", "delete"}:
            raise ValueError("INVALID_OPERATION")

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
            raise RuntimeError("WORKSPACE_OPERATION_TIMEOUT") from exc
        except FileNotFoundError as exc:
            raise RuntimeError("WSL_EXECUTABLE_NOT_FOUND") from exc
        except OSError as exc:
            raise RuntimeError("WORKSPACE_PROCESS_ERROR") from exc

        if process.returncode != 0:
            message = process.stderr.strip()[:2000]
            raise RuntimeError(
                f"WORKSPACE_OPERATION_FAILED: {message}"
            )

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
