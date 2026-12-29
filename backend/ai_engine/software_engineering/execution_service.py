from __future__ import annotations

import logging
import subprocess

from django.conf import settings
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404

from projects.models import Project
from ai_engine.software_engineering.context import ProjectContextBuilder
from ai_engine.software_engineering.code_generator import CodeGenerationService
from ai_engine.software_engineering.build_engine import BuildEngine
from sandbox.models import SandboxJob
from sandbox.services.artifact_service import SandboxArtifactService
from sandbox.services.job_service import SandboxJobService
from sandbox.services.workspace_service import SandboxWorkspaceService
from sandbox.services.file_service import SandboxFileService
from sandbox.services.project_workspace_sync import ProjectWorkspaceSync
from sandbox.tasks import execute_sandbox_job


logger = logging.getLogger(__name__)


class CodingExecutionError(Exception):
    pass


class CodingExecutionService:
    """Generate a project, package its source, then dispatch a trusted runtime."""

    ACTION = "run"

    @staticmethod
    def _requests_windows_exe(goal):
        import re

        text = str(goal or "").casefold()

        windows_requested = any(
            term in text
            for term in ("windows", "win32", "win64", "??????")
        )

        exe_requested = bool(
            re.search(r"\bexe\b|\.exe\b|\bexecutable\b", text)
        ) or "???? ??????" in text

        installer_requested = any(
            term in text
            for term in ("installer", "????", "?????????", "??? ?????")
        )

        return exe_requested or (
            windows_requested and installer_requested
        )

    @classmethod
    def _requests_windows_installer(cls, goal):
        text = str(goal or "").casefold()
        installer_requested = any(
            term in text
            for term in (
                "installer",
                ".iss",
                "setup.exe",
                "\u0646\u0635\u0628",
            )
        )
        return installer_requested and cls._requests_windows_exe(goal)

    def __init__(self):
        self.context_builder = ProjectContextBuilder()
        self.generator = CodeGenerationService()
        self.workspace_service = SandboxWorkspaceService()
        self.artifact_service = SandboxArtifactService()
        self.build_engine = BuildEngine()

    def execute(
        self,
        *,
        user,
        project_id,
        goal,
        mode="autonomous",
        constraints=None,
        provider_name=None,
    ):
        project = get_object_or_404(
            Project.objects.select_related("workspace"),
            pk=project_id,
            workspace__user=user,
        )

        if mode not in {
            SandboxJob.Mode.GUIDED,
            SandboxJob.Mode.AUTONOMOUS,
        }:
            raise ValidationError("Invalid coding mode.")

        context = self.context_builder.build(
            project,
            include_file_contents=True,
        )

        selected_provider = provider_name or getattr(
            settings,
            "CODING_AGENT_LLM_PROVIDER",
            "zai",
        )

        generation = self.generator.generate_staged(
            goal=goal,
            project_context={
                "project_id": context.project_id,
                "project_name": context.project_name,
                "description": context.description,
                "detected_languages": context.detected_languages,
                "detected_frameworks": context.detected_frameworks,
                "project_structure": context.project_structure,
                "relevant_files": context.relevant_files,
            },
            constraints=constraints or [],
            provider_name=selected_provider,
        )

        files = generation.get("files")
        plan = generation.get("target")
        if not isinstance(files, list) or not files:
            raise CodingExecutionError("The code generator returned no project files.")
        if not isinstance(plan, dict):
            raise CodingExecutionError("The code generator returned no valid target plan.")

        runtime = plan.get("runtime")
        if not isinstance(runtime, str) or not runtime.strip():
            raise CodingExecutionError("The project plan has no valid runtime.")
        runtime = runtime.strip().lower()

        entrypoint = generation.get("entrypoint", "")
        if not isinstance(entrypoint, str):
            raise CodingExecutionError("The project plan has an invalid entrypoint.")

        has_requirements = any(
            isinstance(item, dict)
            and item.get("path") == "requirements.txt"
            and isinstance(item.get("content"), str)
            and bool(item["content"].strip())
            for item in files
        )

        job = SandboxJobService.create_job(
            user=user,
            project_id=project.id,
            instruction=goal,
            mode=mode,
            configuration={
                "source": "coding_agent",
                "generation_summary": str(generation.get("summary", ""))[:2000],
                "target_platform": str(plan.get("platform", ""))[:100],
                "target_runtime": runtime[:100],
            },
        )

        workspace_created = False
        dispatched = False
        project_snapshot = None

        try:
            sync_service = ProjectWorkspaceSync()
            project_snapshot = sync_service.create_snapshot(project)

            self.workspace_service.create_workspace(str(job.id))
            workspace_created = True

            workspace_path = f"/opt/omniai-sandbox/jobs/{job.id}"

            wsl_source = subprocess.run(
                ["wsl", "-d", "Debian13", "-u", "root", "--",
                 "wslpath", "-a", project_snapshot["snapshot_path"]],
                check=True, capture_output=True, text=True, timeout=30,
            ).stdout.strip()

            subprocess.run(
                ["wsl", "-d", "Debian13", "-u", "root", "--",
                 "cp", "-a", f"{wsl_source}/.", workspace_path],
                check=True, capture_output=True, text=True, timeout=120,
            )

            subprocess.run(
                ["wsl", "-d", "Debian13", "-u", "root", "--",
                 "chown", "-R", "65532:65532", workspace_path],
                check=True, capture_output=True, text=True, timeout=120,
            )

            file_service = SandboxFileService(workspace_path)

            for item in files:
                if not isinstance(item, dict):
                    raise CodingExecutionError("Invalid generated file entry.")

                relative_path = item.get("path")
                content = item.get("content")

                if not isinstance(relative_path, str) or not isinstance(content, str):
                    raise CodingExecutionError("Invalid generated file path or content.")

                file_service.write_file(relative_path, content)

            # Always create and persist the source archive before attempting execution.
            artifact = self.artifact_service.create_zip(str(job.id))
            artifact_metadata = {
                key: value
                for key, value in artifact.items()
                if key != "path"
            }

            language = str(plan.get("language") or "").strip()
            build_requested = self._requests_windows_exe(goal)
            build_plan = None
            build_error = None
            build_status = "not_requested"

            if build_requested:
                if language.casefold() != "python":
                    build_status = "unsupported_language"
                    build_error = (
                        "Windows EXE packaging is currently supported "
                        "only for Python projects."
                    )
                else:
                    try:
                        build_plan = self.build_engine.create_windows_exe_plan(
                            language,
                            entrypoint,
                        )
                        build_status = (
                            "plan_ready"
                            if build_plan.get("available")
                            else "unavailable"
                        )
                        if not build_plan.get("available"):
                            build_error = build_plan.get("reason") or (
                                "Windows EXE build is unavailable."
                            )
                    except (ValueError, TypeError) as exc:
                        build_status = "invalid_plan"
                        build_error = str(exc)[:1000]

            build_metadata = {
                "status": build_status,
                "target": "windows_exe" if build_requested else None,
                "language": language[:100],
                "strategy": str(generation.get("build_strategy", ""))[:2000],
                "model_command_ignored": bool(generation.get("build_command")),
                "available": bool(build_plan and build_plan.get("available")),
                "execution_enabled": False,
                "plan": build_plan,
                "error": build_error,
            }

            installer_requested = self._requests_windows_installer(goal)
            installer_plan = None
            installer_error = None
            installer_status = "not_requested"

            if installer_requested:
                if language.casefold() != "python":
                    installer_status = "unsupported_language"
                    installer_error = (
                        "Windows Installer packaging is currently supported "
                        "only for Python projects."
                    )
                else:
                    try:
                        installer_plan = (
                            self.build_engine.create_windows_installer_plan()
                        )
                        exe_ready = bool(
                            build_plan and build_plan.get("available")
                        )
                        installer_ready = bool(
                            installer_plan.get("available") and exe_ready
                        )
                        installer_status = (
                            "plan_ready" if installer_ready else "unavailable"
                        )

                        if not exe_ready:
                            installer_error = (
                                "A Windows EXE build plan must be available first. "
                                + str(build_error or "Windows EXE build unavailable.")
                            )
                        elif not installer_plan.get("available"):
                            installer_error = installer_plan.get("reason") or (
                                "Windows Installer build is unavailable."
                            )
                    except (ValueError, TypeError) as exc:
                        installer_status = "invalid_plan"
                        installer_error = str(exc)[:1000]

            installer_metadata = {
                "status": installer_status,
                "target": "windows_installer" if installer_requested else None,
                "language": language[:100],
                "available": bool(
                    installer_plan
                    and installer_plan.get("available")
                    and build_plan
                    and build_plan.get("available")
                ),
                "execution_enabled": False,
                "requires_windows_exe_build": installer_requested,
                "exe_build_status": build_status if installer_requested else None,
                "plan": installer_plan,
                "error": installer_error,
            }

            job.result = {
                **(job.result if isinstance(job.result, dict) else {}),
                "artifact": artifact_metadata,
                "build": build_metadata,
                "installer": installer_metadata,
                "project_snapshot": {
                    "snapshot_id": project_snapshot["snapshot_id"],
                    "file_count": project_snapshot["file_count"],
                },
                "generation": {
                    "summary": str(generation.get("summary", ""))[:5000],
                    "file_count": len(files),
                    "target_platform": str(plan.get("platform", ""))[:100],
                    "target_runtime": runtime[:100],
                    "language": str(plan.get("language", ""))[:100],
                    "framework": str(plan.get("framework", ""))[:200],
                },
            }
            job.save(update_fields=["result", "updated_at"])

            allowed_runtimes = SandboxJobService.ALLOWED_EXECUTION_ACTIONS
            if runtime not in allowed_runtimes:
                SandboxJobService.transition_internal(
                    job_id=job.id,
                    new_status=SandboxJob.Status.PREPARING,
                )
                SandboxJobService.transition_internal(
                    job_id=job.id,
                    new_status=SandboxJob.Status.FAILED,
                    error_code="RUNTIME_NOT_AVAILABLE",
                    error_message=(
                        f"The {runtime} runtime is not currently available in the "
                        "isolated sandbox. Your generated source ZIP is ready."
                    ),
                )
                self.workspace_service.delete_workspace(str(job.id))
                workspace_created = False

                return {
                    "job_id": str(job.id),
                    "status": SandboxJob.Status.FAILED,
                    "summary": generation.get("summary", ""),
                    "file_count": len(files),
                    "runtime": runtime,
                    "action": self.ACTION,
                    "artifact": artifact_metadata,
                    "build": build_metadata,
                    "installer": installer_metadata,
                    "execution_enabled": False,
                }

            if self.ACTION not in allowed_runtimes[runtime]:
                raise CodingExecutionError(
                    f"The {runtime} runtime does not support the requested action."
                )

            if runtime in {"python", "node"}:
                if not entrypoint:
                    raise CodingExecutionError(
                        f"The generated {runtime} project has no execution entrypoint."
                    )
                if (
                    entrypoint.startswith("/")
                    or "\\" in entrypoint
                    or "\x00" in entrypoint
                    or any(part in ("", ".", "..") for part in entrypoint.split("/"))
                ):
                    raise CodingExecutionError("The generated entrypoint is not a safe relative path.")
                if not any(
                    isinstance(item, dict) and item.get("path") == entrypoint
                    for item in files
                ):
                    raise CodingExecutionError(
                        "The planned execution entrypoint is missing from generated files."
                    )

            SandboxJobService.set_execution_spec_internal(
                job_id=job.id,
                execution_spec={
                    "runtime": runtime,
                    "action": self.ACTION,
                    "entrypoint": entrypoint,
                    "run_args": generation.get("run_args", []),
                    "stdin": generation.get("stdin", ""),
                    "install_dependencies": (
                        has_requirements and runtime == "python"
                    ),
                },
            )

            execute_sandbox_job.delay(str(job.id))
            dispatched = True

            return {
                "job_id": str(job.id),
                "status": SandboxJob.Status.QUEUED,
                "summary": generation.get("summary", ""),
                "file_count": len(files),
                "runtime": runtime,
                "action": self.ACTION,
                "artifact": artifact_metadata,
                "build": build_metadata,
                "installer": installer_metadata,
                "execution_enabled": True,
            }

        except Exception:
            logger.exception("Could not prepare Coding Agent job %s", job.id)

            try:
                current_job = SandboxJob.objects.get(pk=job.id)
                if current_job.status == SandboxJob.Status.QUEUED:
                    SandboxJobService.transition_internal(
                        job_id=job.id,
                        new_status=SandboxJob.Status.PREPARING,
                    )
                    current_job.refresh_from_db()

                if current_job.status == SandboxJob.Status.PREPARING:
                    SandboxJobService.transition_internal(
                        job_id=job.id,
                        new_status=SandboxJob.Status.FAILED,
                        error_code="CODING_PREPARATION_FAILED",
                        error_message=(
                            "Coding Agent could not prepare the sandbox execution. "
                            "If source packaging completed, the ZIP remains available."
                        ),
                    )
            except Exception:
                logger.exception("Could not mark Coding Agent job as failed: %s", job.id)

            if workspace_created and not dispatched:
                try:
                    self.workspace_service.delete_workspace(str(job.id))
                except Exception:
                    logger.exception("Could not clean up sandbox workspace %s", job.id)

            raise
