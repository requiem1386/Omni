import base64
import json
import subprocess
import uuid


class SandboxFileService:
    MAX_FILE_SIZE = 5 * 1024 * 1024
    MAX_TOTAL_FILES = 2000
    DISTRO = "Debian13"
    HELPER = "/usr/local/bin/omniai-sandbox-helper.py"

    def __init__(self, workspace_path):
        self.job_id = self._extract_job_id(workspace_path)

        from .workspace_service import SandboxWorkspaceService

        workspace_service = SandboxWorkspaceService()
        if not workspace_service.workspace_exists(self.job_id):
            raise ValueError("Workspace does not exist.")

    def _execute(self, operation, *args, input_data=None):
        command = [
            "wsl", "-d", self.DISTRO,
            "-u", "root", "--",
            "python3", self.HELPER,
            operation, self.job_id, *args,
        ]

        try:
            process = subprocess.run(
                command,
                input=input_data,
                capture_output=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("SANDBOX_FILE_OPERATION_TIMEOUT") from exc
        except FileNotFoundError as exc:
            raise RuntimeError("WSL_EXECUTABLE_NOT_FOUND") from exc
        except OSError as exc:
            raise RuntimeError("SANDBOX_FILE_PROCESS_ERROR") from exc

        if process.returncode != 0:
            message = process.stderr.decode("utf-8", errors="replace")[:2000]
            raise RuntimeError(f"SANDBOX_FILE_OPERATION_FAILED: {message}")

        try:
            result = json.loads(process.stdout.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError("INVALID_HELPER_RESPONSE") from exc

        if not isinstance(result, dict) or "error" in result:
            raise RuntimeError("INVALID_HELPER_RESULT")

        return result

    def write_file(self, relative_path, content):
        if not isinstance(content, (str, bytes)):
            raise ValueError("File content must be text or bytes.")

        encoded = content.encode("utf-8") if isinstance(content, str) else content

        if len(encoded) > self.MAX_FILE_SIZE:
            raise ValueError("File exceeds the size limit.")

        result = self._execute(
            "write",
            self._validate_relative_path(relative_path),
            input_data=encoded,
        )

        return {
            "path": result["path"],
            "size": result["size"],
        }

    def read_file(self, relative_path):
        result = self._execute(
            "read",
            self._validate_relative_path(relative_path),
        )

        try:
            content = base64.b64decode(
                result["content"],
                validate=True,
            )
        except (ValueError, KeyError) as exc:
            raise RuntimeError("INVALID_FILE_CONTENT") from exc

        if len(content) > self.MAX_FILE_SIZE:
            raise RuntimeError("FILE_EXCEEDS_SIZE_LIMIT")

        if isinstance(content, bytes):
            try:
                return content.decode("utf-8")
            except UnicodeDecodeError:
                return content

    def list_files(self):
        result = self._execute("list")
        files = result.get("files")

        if not isinstance(files, list) or len(files) > self.MAX_TOTAL_FILES:
            raise RuntimeError("INVALID_FILE_LIST")

        return files

    @staticmethod
    def _extract_job_id(workspace_path):
        if not isinstance(workspace_path, (str, uuid.UUID)):
            raise ValueError("Invalid workspace path.")

        value = str(workspace_path).rstrip("/").split("/")[-1]

        try:
            return str(uuid.UUID(value))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid workspace path.") from exc

    @staticmethod
    def _validate_relative_path(relative_path):
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError("File path is required.")

        if "\x00" in relative_path or "\\" in relative_path:
            raise ValueError("Invalid file path.")

        parts = relative_path.split("/")

        if any(part in ("", ".", "..") for part in parts):
            raise ValueError("Invalid file path.")

        if relative_path.startswith("/"):
            raise ValueError("Absolute paths are not allowed.")

        return relative_path
