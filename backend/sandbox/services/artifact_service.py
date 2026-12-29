import os
import subprocess
import threading
import uuid
import zipfile

from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings


class SandboxArtifactService:
    DISTRO = "Debian13"
    HELPER = "/usr/local/bin/omniai-sandbox-helper.py"

    MAX_FILES = 10000
    MAX_FILE_SIZE = 25 * 1024 * 1024
    MAX_TOTAL_SIZE = 500 * 1024 * 1024
    MAX_ARCHIVE_SIZE = 500 * 1024 * 1024
    MAX_STDERR_BYTES = 8192
    PROCESS_TIMEOUT_SECONDS = 600

    def __init__(self):
        self.artifact_root = (
            Path(settings.BASE_DIR)
            / "media"
            / "sandbox-artifacts"
        ).resolve()

        self.artifact_root.mkdir(parents=True, exist_ok=True)

    def create_zip(self, job_id):
        job_id = self._validate_job_id(job_id)

        command = [
            "wsl", "-d", self.DISTRO, "-u", "root", "--",
            "python3", self.HELPER, "zip", job_id,
        ]

        artifact_id = uuid.uuid4()
        artifact_name = f"{job_id}-{artifact_id.hex}.zip"
        destination = self.artifact_root / artifact_name
        temporary_path = None

        try:
            with NamedTemporaryFile(
                mode="wb",
                suffix=".tmp",
                prefix=".artifact-",
                dir=self.artifact_root,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)

                stderr_buffer = bytearray()
                output_state = {
                    "size": 0,
                    "overflow": False,
                    "error": None,
                }

                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=False,
                    bufsize=0,
                )

                stdout_thread = threading.Thread(
                    target=self._copy_bounded_stdout,
                    args=(process, temporary, output_state),
                    daemon=True,
                )

                stderr_thread = threading.Thread(
                    target=self._drain_stderr,
                    args=(process.stderr, stderr_buffer),
                    daemon=True,
                )

                stdout_thread.start()
                stderr_thread.start()

                try:
                    process.wait(
                        timeout=self.PROCESS_TIMEOUT_SECONDS
                    )
                except subprocess.TimeoutExpired as exc:
                    process.kill()
                    process.wait()
                    raise RuntimeError(
                        "ZIP_CREATION_TIMEOUT"
                    ) from exc

                stdout_thread.join(timeout=15)
                stderr_thread.join(timeout=15)

                if stdout_thread.is_alive() or stderr_thread.is_alive():
                    process.kill()
                    raise RuntimeError("ZIP_OUTPUT_READER_STUCK")

                if output_state["overflow"]:
                    raise ValueError(
                        "Artifact archive exceeds size limit."
                    )

                if output_state["error"]:
                    raise RuntimeError(
                        f"ZIP_OUTPUT_FAILED: {output_state['error']}"
                    )

                temporary.flush()
                os.fsync(temporary.fileno())

            if process.returncode != 0:
                message = bytes(stderr_buffer).decode(
                    "utf-8",
                    errors="replace",
                )[:2000]

                raise RuntimeError(
                    f"ZIP_CREATION_FAILED: {message}"
                )

            archive_size = temporary_path.stat().st_size

            if not 0 < archive_size <= self.MAX_ARCHIVE_SIZE:
                raise ValueError("Invalid artifact archive size.")

            if not zipfile.is_zipfile(temporary_path):
                raise RuntimeError("INVALID_ZIP_ARCHIVE")

            with zipfile.ZipFile(
                temporary_path,
                mode="r",
            ) as archive:
                infos = archive.infolist()

                if not infos:
                    raise ValueError("Workspace contains no files.")

                if len(infos) > self.MAX_FILES:
                    raise ValueError("Too many files in archive.")

                total_size = 0
                seen_names = set()

                for info in infos:
                    if info.is_dir():
                        raise ValueError(
                            "Unexpected directory entry."
                        )

                    name = info.filename
                    parts = name.split("/")

                    if (
                        not name
                        or name.startswith("/")
                        or "\\" in name
                        or ":" in parts[0]
                        or any(
                            part in ("", ".", "..")
                            for part in parts
                        )
                    ):
                        raise ValueError("Unsafe archive path.")

                    normalized_name = "/".join(parts).casefold()

                    if normalized_name in seen_names:
                        raise ValueError("Duplicate archive entry.")

                    seen_names.add(normalized_name)

                    if info.file_size > self.MAX_FILE_SIZE:
                        raise ValueError(
                            "Artifact file exceeds size limit."
                        )

                    total_size += info.file_size

                    if total_size > self.MAX_TOTAL_SIZE:
                        raise ValueError(
                            "Workspace exceeds total size limit."
                        )

                    if info.flag_bits & 0x1:
                        raise ValueError(
                            "Encrypted entries are not allowed."
                        )

                    if info.compress_type not in (
                        zipfile.ZIP_STORED,
                        zipfile.ZIP_DEFLATED,
                    ):
                        raise ValueError(
                            "Unsupported ZIP compression."
                        )

                    if info.file_size and info.compress_size == 0:
                        raise ValueError(
                            "Invalid ZIP entry size."
                        )

                    if (
                        info.file_size > 1024 * 1024
                        and info.compress_size > 0
                        and info.file_size / info.compress_size > 1000
                    ):
                        raise ValueError(
                            "Suspicious ZIP compression ratio."
                        )

                corrupt_file = archive.testzip()

                if corrupt_file is not None:
                    raise RuntimeError(
                        f"ZIP_INTEGRITY_FAILED: {corrupt_file}"
                    )

            os.replace(temporary_path, destination)
            temporary_path = None

            return {
                "artifact_id": str(artifact_id),
                "job_id": job_id,
                "name": artifact_name,
                "format": "zip",
                "path": str(destination),
                "file_count": len(infos),
                "source_size": total_size,
                "archive_size": archive_size,
            }

        except FileNotFoundError as exc:
            raise RuntimeError(
                "WSL_EXECUTABLE_NOT_FOUND"
            ) from exc

        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink(missing_ok=True)

    def save_windows_artifact(self, job_id, source_path, artifact_type):
        job_id = self._validate_job_id(job_id)

        allowed_types = {"windows_exe", "windows_installer"}
        if artifact_type not in allowed_types:
            raise ValueError("Unsupported Windows artifact type.")

        source = Path(source_path)

        if source.is_symlink() or not source.is_file():
            raise ValueError("Invalid Windows artifact source.")

        if source.suffix.casefold() != ".exe":
            raise ValueError("Windows artifacts must use the .exe extension.")

        source_size = source.stat().st_size
        if not 0 < source_size <= self.MAX_ARCHIVE_SIZE:
            raise ValueError("Invalid Windows artifact size.")

        artifact_id = uuid.uuid4()
        artifact_name = f"{job_id}-{artifact_id.hex}.exe"
        destination = self.artifact_root / artifact_name
        temporary_path = None
        copied_size = 0

        try:
            with source.open("rb") as source_file:
                with NamedTemporaryFile(
                    mode="wb",
                    suffix=".tmp",
                    prefix=".windows-artifact-",
                    dir=self.artifact_root,
                    delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)

                    while True:
                        chunk = source_file.read(1024 * 1024)
                        if not chunk:
                            break

                        copied_size += len(chunk)
                        if copied_size > self.MAX_ARCHIVE_SIZE:
                            raise ValueError(
                                "Windows artifact exceeds size limit."
                            )

                        temporary.write(chunk)

                    temporary.flush()
                    os.fsync(temporary.fileno())

            if copied_size != source_size or copied_size <= 0:
                raise ValueError("Windows artifact changed during storage.")

            os.replace(temporary_path, destination)
            temporary_path = None

            return {
                "artifact_id": str(artifact_id),
                "job_id": job_id,
                "name": artifact_name,
                "format": artifact_type,
                "path": str(destination),
                "source_size": copied_size,
                "archive_size": copied_size,
            }

        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink(missing_ok=True)

    @classmethod
    def _copy_bounded_stdout(cls, process, destination, state):
        try:
            while True:
                chunk = process.stdout.read(1024 * 1024)

                if not chunk:
                    break

                new_size = state["size"] + len(chunk)

                if new_size > cls.MAX_ARCHIVE_SIZE:
                    state["overflow"] = True
                    process.kill()
                    break

                destination.write(chunk)
                state["size"] = new_size

        except (OSError, ValueError) as exc:
            state["error"] = str(exc)

    @classmethod
    def _drain_stderr(cls, stream, buffer):
        try:
            while True:
                chunk = stream.read(4096)

                if not chunk:
                    break

                remaining = cls.MAX_STDERR_BYTES - len(buffer)

                if remaining > 0:
                    buffer.extend(chunk[:remaining])

        except (OSError, ValueError):
            pass

    @staticmethod
    def _validate_job_id(job_id):
        try:
            return str(uuid.UUID(str(job_id)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid sandbox job ID.") from exc
