import logging
import subprocess
import tempfile

from celery import shared_task
from django.core.exceptions import ValidationError

from sandbox.models import SandboxJob
from sandbox.services.job_service import SandboxJobService
from sandbox.services.workspace_service import SandboxWorkspaceService
from sandbox.services.docker_runner import DockerSandboxRunner
from sandbox.services.artifact_service import SandboxArtifactService
from sandbox.services.dependency_service import SandboxDependencyService
from sandbox.services.file_service import SandboxFileService


logger = logging.getLogger(__name__)


class SandboxWorkerError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


class SandboxJobWorker:
    """
    Executes trusted, prevalidated Coding Agent execution specifications.

    Raw user instructions are never converted into shell commands here.
    """

    ALLOWED_RUNTIMES = {
        "python": {
            "image": "omniai-python:3.14",
            "commands": {
                "run": ["python3", "-B", "main.py"],
                "test": ["python3", "-B", "-m", "unittest", "discover"],
            },
        },
        "node": {
            "image": "node:22-slim",
            "commands": {
                "run": ["node", "index.js"],
                "test": ["node", "--test"],
            },
        },
        "alpine": {
            "image": "alpine:latest",
            "commands": {
                "run": ["sh", "-c", "echo Sandbox runtime ready"],
            },
        },
    }

    def __init__(self):
        self.workspace_service = SandboxWorkspaceService()
        self.runner = DockerSandboxRunner()
        self.artifact_service = SandboxArtifactService()
        self.dependency_service = SandboxDependencyService()

    def execute(self, job):
        job_id = str(job.id)
        workspace_path = None

        try:
            execution_spec = job.execution_spec

            if (
                not isinstance(execution_spec, dict)
                or not {"runtime", "action"}.issubset(execution_spec.keys())
                or set(execution_spec.keys()) - {
                    "runtime", "action", "stdin", "install_dependencies",
                    "entrypoint", "run_args",
                }
            ):
                raise SandboxWorkerError(
                    "EXECUTION_SPEC_REQUIRED",
                    "Coding Agent has not supplied a valid execution specification.",
                )

            runtime = execution_spec.get("runtime")
            action = execution_spec.get("action")

            if not isinstance(runtime, str) or not isinstance(action, str):
                raise SandboxWorkerError(
                    "INVALID_EXECUTION_SPEC",
                    "Runtime and action must be strings.",
                )

            runtime_config = self.ALLOWED_RUNTIMES.get(runtime)

            if runtime_config is None:
                raise SandboxWorkerError(
                    "UNSUPPORTED_RUNTIME",
                    "Requested runtime is not supported.",
                )

            entrypoint = execution_spec.get("entrypoint", "")

            if not isinstance(entrypoint, str):
                raise SandboxWorkerError(
                    "INVALID_ENTRYPOINT",
                    "Execution entrypoint must be text.",
                )

            if entrypoint and (
                entrypoint.startswith("/")
                or "\\" in entrypoint
                or "\x00" in entrypoint
                or any(part in ("", ".", "..") for part in entrypoint.split("/"))
            ):
                raise SandboxWorkerError(
                    "INVALID_ENTRYPOINT",
                    "Execution entrypoint is not a safe relative path.",
                )

            run_args = execution_spec.get("run_args", [])

            if not isinstance(run_args, list) or len(run_args) > 29:
                raise SandboxWorkerError(
                    "INVALID_RUN_ARGS",
                    "Execution arguments must be a list with at most 29 items.",
                )

            if any(
                not isinstance(arg, str)
                or not arg
                or len(arg) > 1024
                or "\x00" in arg
                for arg in run_args
            ):
                raise SandboxWorkerError(
                    "INVALID_RUN_ARGS",
                    "Execution arguments contain an invalid value.",
                )

            if sum(len(arg.encode("utf-8")) for arg in run_args) > 4096:
                raise SandboxWorkerError(
                    "INVALID_RUN_ARGS",
                    "Execution arguments exceed 4 KiB.",
                )

            if run_args and action != "run":
                raise SandboxWorkerError(
                    "INVALID_RUN_ARGS",
                    "Execution arguments are only supported for run actions.",
                )

            if runtime in {"python", "node"} and action == "run":
                if not entrypoint:
                    raise SandboxWorkerError(
                        "ENTRYPOINT_REQUIRED",
                        "The generated project has no execution entrypoint.",
                    )

                if runtime == "python":
                    if entrypoint.endswith("/__main__.py"):
                        package_path = entrypoint[:-len("/__main__.py")]
                        module_name = package_path.replace("/", ".")

                        if not module_name:
                            raise SandboxWorkerError(
                                "INVALID_ENTRYPOINT",
                                "A package entrypoint must be inside a package directory.",
                            )

                        command = ["python3", "-B", "-m", module_name]
                    else:
                        command = ["python3", "-B", entrypoint]
                else:
                    command = ["node", entrypoint]
            else:
                command = runtime_config["commands"].get(action)

            if command is None:
                raise SandboxWorkerError(
                    "UNSUPPORTED_ACTION",
                    "Requested runtime action is not supported.",
                )

            if run_args:
                if runtime not in {"python", "node"} or action != "run":
                    raise SandboxWorkerError(
                        "INVALID_RUN_ARGS",
                        "Arguments are unsupported for this runtime action.",
                    )
                command = [*command, *run_args]

            # Reuse a workspace prepared by the trusted Coding Agent service.
            # Create one only when this job does not have an existing workspace.
            if not self.workspace_service.workspace_exists(job_id):
                self.workspace_service.create_workspace(job_id)

            workspace_path = f"/opt/omniai-sandbox/jobs/{job_id}"
            # Validate regular Python package markers before using -m.
            # This catches incomplete package trees before Docker execution.
            if runtime == "python" and entrypoint.endswith("/__main__.py"):
                try:
                    listed_files = SandboxFileService(workspace_path).list_files()
                except (ValueError, RuntimeError) as exc:
                    raise SandboxWorkerError(
                        "PACKAGE_VALIDATION_FAILED",
                        f"Could not inspect Python package files: {exc}",
                    ) from exc

                if not isinstance(listed_files, list):
                    raise SandboxWorkerError(
                        "PACKAGE_VALIDATION_FAILED",
                        "Workspace returned an invalid file listing.",
                    )

                file_paths = set()

                for item in listed_files:
                    if not isinstance(item, dict):
                        raise SandboxWorkerError(
                            "PACKAGE_VALIDATION_FAILED",
                            "Workspace returned an invalid file entry.",
                        )

                    path = item.get("path")
                    if not isinstance(path, str) or not path:
                        raise SandboxWorkerError(
                            "PACKAGE_VALIDATION_FAILED",
                            "Workspace returned a file without a valid path.",
                        )

                    file_paths.add(path)

                package_path = entrypoint[:-len("/__main__.py")]
                package_parts = package_path.split("/")
                required_markers = [
                    "/".join(package_parts[:index]) + "/__init__.py"
                    for index in range(1, len(package_parts) + 1)
                ]

                missing_markers = [
                    marker
                    for marker in required_markers
                    if marker not in file_paths
                ]

                if missing_markers:
                    raise SandboxWorkerError(
                        "PACKAGE_MARKER_MISSING",
                        "Python package is incomplete. Missing: "
                        + ", ".join(missing_markers),
                    )

            dependency_path = None

            stdin_data = execution_spec.get("stdin", "")

            if not isinstance(stdin_data, str):
                raise SandboxWorkerError(
                    "INVALID_STDIN",
                    "Sandbox input must be a string.",
                )

            if len(stdin_data.encode("utf-8")) > 32768:
                raise SandboxWorkerError(
                    "STDIN_TOO_LARGE",
                    "Sandbox input exceeds the 32 KiB limit.",
                )

            install_dependencies = execution_spec.get(
                "install_dependencies", False
            )
            if not isinstance(install_dependencies, bool):
                raise SandboxWorkerError(
                    "INVALID_DEPENDENCY_OPTION",
                    "Dependency installation flag must be boolean.",
                )

            if install_dependencies:
                if runtime != "python":
                    raise SandboxWorkerError(
                        "DEPENDENCIES_UNSUPPORTED_FOR_RUNTIME",
                        "Automatic requirements installation currently supports Python only.",
                    )
                try:
                    dependency_path = self.dependency_service.install_requirements(
                        job_id,
                        workspace_path,
                    )
                except (ValueError, RuntimeError) as exc:
                    raise SandboxWorkerError(
                        "DEPENDENCY_INSTALLATION_FAILED",
                        str(exc),
                    ) from exc

            if hasattr(job, "refresh_from_db"):
                job.refresh_from_db()
            merged_result = dict(getattr(job, 'result', {}) or {})
            merged_result.update({
                "workspace": {"initialized": True},
                "dependencies": {
                    "installed": dependency_path is not None,
                },
            })

            SandboxJobService.transition_internal(
                job_id=job_id,
                new_status=SandboxJob.Status.RUNNING,
                result=merged_result,
            )
            if hasattr(job, "refresh_from_db"):
                job.refresh_from_db()

            result = self.runner.execute(
                job_id=job_id,
                workspace_path=workspace_path,
                command=command,
                stdin_data=stdin_data,
                image=runtime_config["image"],
                timeout_seconds=job.timeout_seconds,
                memory_limit_mb=job.memory_limit_mb,
                cpu_limit=job.cpu_limit,
                pids_limit=job.pids_limit,
                dependency_path=dependency_path,
            )

            execution_result = {
                "success": result.success,
                "exit_code": result.exit_code,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "timed_out": result.timed_out,
                "error": result.error,
                "runtime": runtime,
                "action": action,
            }

            if result.timed_out:
                if hasattr(job, "refresh_from_db"):
                    job.refresh_from_db()
                timeout_result = dict(getattr(job, 'result', {}) or {})
                timeout_result["execution"] = execution_result

                SandboxJobService.transition_internal(
                    job_id=job_id,
                    new_status=SandboxJob.Status.TIMED_OUT,
                    result=timeout_result,
                    error_code="EXECUTION_TIMEOUT",
                    error_message="Sandbox execution exceeded its time limit.",
                )
                return execution_result

            if not result.success:
                raise SandboxWorkerError(
                    "EXECUTION_FAILED",
                    result.error or result.stderr or "Sandbox execution failed.",
                )

            if hasattr(job, "refresh_from_db"):
                job.refresh_from_db()
            final_result = dict(getattr(job, 'result', {}) or {})

            # Reuse the ZIP created by CodingExecutionService.
            # Other sandbox jobs still receive an artifact here.
            if not isinstance(final_result.get("artifact"), dict):
                artifact = self.artifact_service.create_zip(job_id)
                final_result["artifact"] = {
                    "artifact_id": artifact["artifact_id"],
                    "name": artifact["name"],
                    "format": artifact["format"],
                    "file_count": artifact["file_count"],
                    "archive_size": artifact["archive_size"],
                }

            final_result["execution"] = execution_result

            # Apply successful Coding Agent changes to the persistent project.
            snapshot_info = final_result.get("project_snapshot")

            if isinstance(snapshot_info, dict):
                snapshot_id = snapshot_info.get("snapshot_id")

                if not isinstance(snapshot_id, str) or not snapshot_id:
                    raise SandboxWorkerError(
                        "INVALID_PROJECT_SNAPSHOT",
                        "Project snapshot metadata is invalid.",
                    )

                from sandbox.services.project_workspace_sync import (
                    ProjectWorkspaceSync,
                )

                with tempfile.TemporaryDirectory(
                    prefix="omniai-project-sync-"
                ) as temporary_directory:

                    wsl_target = subprocess.run(
                        [
                            "wsl", "-d", "Debian13", "-u", "root", "--",
                            "wslpath", "-a", temporary_directory,
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    ).stdout.strip()

                    subprocess.run(
                        [
                            "wsl", "-d", "Debian13", "-u", "root", "--",
                            "cp", "-a",
                            f"/opt/omniai-sandbox/jobs/{job_id}/.",
                            f"{wsl_target}/",
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )

                    sync_result = ProjectWorkspaceSync().apply_snapshot_changes(
                        project=job.project,
                        snapshot_id=snapshot_id,
                        modified_workspace=temporary_directory,
                        allow_deletions=False,
                    )

                final_result["project_sync"] = sync_result

            SandboxJobService.transition_internal(
                job_id=job_id,
                new_status=SandboxJob.Status.SUCCEEDED,
                result=final_result,
            )

            return {
                **execution_result,
                "artifact": final_result["artifact"],
            }

        except SandboxWorkerError as exc:
            self._fail(job_id, exc.code, exc.message)
            return {
                "success": False,
                "error_code": exc.code,
                "error": exc.message,
            }

        except (ValidationError, ValueError) as exc:
            logger.exception("Sandbox job validation failed: %s", job_id)
            self._fail(
                job_id,
                "SANDBOX_VALIDATION_ERROR",
                str(exc),
            )
            return {
                "success": False,
                "error_code": "SANDBOX_VALIDATION_ERROR",
                "error": str(exc),
            }

        except Exception:
            logger.exception("Unexpected sandbox worker error: %s", job_id)
            self._fail(
                job_id,
                "SANDBOX_WORKER_ERROR",
                "An unexpected sandbox worker error occurred.",
            )
            return {
                "success": False,
                "error_code": "SANDBOX_WORKER_ERROR",
                "error": "An unexpected sandbox worker error occurred.",
            }

        finally:
            try:
                if self.dependency_service.dependencies_exist(job_id):
                    self.dependency_service.delete_dependencies(job_id)
            except Exception:
                logger.exception(
                    "Could not clean dependency directory for job: %s",
                    job_id,
                )

    @staticmethod
    def _fail(job_id, code, message):
        try:
            job = SandboxJob.objects.filter(pk=job_id).first()

            if job is None or job.is_terminal:
                return

            if job.status == SandboxJob.Status.QUEUED:
                SandboxJobService.transition_internal(
                    job_id=job_id,
                    new_status=SandboxJob.Status.PREPARING,
                )
                if hasattr(job, "refresh_from_db"):
                    job.refresh_from_db()
                else:
                    job.status = SandboxJob.Status.PREPARING

            if job.status == SandboxJob.Status.PREPARING:
                SandboxJobService.transition_internal(
                    job_id=job_id,
                    new_status=SandboxJob.Status.FAILED,
                    error_code=code,
                    error_message=message,
                )
                return

            if job.status == SandboxJob.Status.RUNNING:
                SandboxJobService.transition_internal(
                    job_id=job_id,
                    new_status=SandboxJob.Status.FAILED,
                    error_code=code,
                    error_message=message,
                )

        except Exception:
            logger.exception(
                "Could not mark sandbox job as failed: %s",
                job_id,
            )



@shared_task(
    bind=True,
    name="sandbox.execute_sandbox_job",
    acks_late=True,
    reject_on_worker_lost=True,
)
def execute_sandbox_job(self, job_id):
    """
    Celery entry point. Claims each queued job exactly once.
    """

    job = SandboxJob.objects.filter(pk=job_id).first()

    if job is None:
        logger.warning("Sandbox job not found: %s", job_id)
        return {
            "success": False,
            "error_code": "JOB_NOT_FOUND",
        }

    if job.status != SandboxJob.Status.QUEUED:
        logger.info(
            "Sandbox job already claimed or finished: %s (%s)",
            job_id,
            job.status,
        )
        return {
            "success": False,
            "error_code": "JOB_NOT_QUEUED",
            "status": job.status,
        }

    try:
        SandboxJobService.transition_internal(
            job_id=job_id,
            new_status=SandboxJob.Status.PREPARING,
        )
    except ValidationError:
        logger.info("Sandbox job claim lost: %s", job_id)
        return {
            "success": False,
            "error_code": "JOB_CLAIM_FAILED",
        }

    if hasattr(job, "refresh_from_db"):
        job.refresh_from_db()

    return SandboxJobWorker().execute(job)
