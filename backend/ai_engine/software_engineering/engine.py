from __future__ import annotations

from dataclasses import asdict
from typing import Any

from projects.models import Project

from .context import ProjectContextBuilder
from .orchestrator import EngineeringOrchestrator
from .planner import SoftwareEngineeringPlanner
from .schemas import (
    EngineeringMode,
    EngineeringPhase,
    EngineeringRequest,
    EngineeringResult,
    EngineeringTaskStatus,
)


class SoftwareEngineeringEngine:
    """
    Main entry point for OmniAI software engineering workflows.

    Planning and scheduling only.
    No file modification, code execution, or external actions.
    """

    def __init__(
        self,
        context_builder: ProjectContextBuilder | None = None,
        planner: SoftwareEngineeringPlanner | None = None,
        orchestrator: EngineeringOrchestrator | None = None,
    ):
        self.context_builder = context_builder or ProjectContextBuilder()
        self.planner = planner or SoftwareEngineeringPlanner()
        self.orchestrator = orchestrator or EngineeringOrchestrator()

    def plan(
        self,
        project: Project,
        goal: str,
        mode: EngineeringMode = EngineeringMode.GUIDED,
        constraints: list[str] | None = None,
        provider_name: str | None = None,
        include_file_contents: bool = False,
    ) -> EngineeringResult:
        request = EngineeringRequest(
            goal=goal,
            project_id=str(project.id),
            mode=mode,
            phase=EngineeringPhase.UNDERSTANDING,
            constraints=constraints or [],
        )

        try:
            request.validate()

            project_context = self.context_builder.build(
                project=project,
                include_file_contents=include_file_contents,
            )

            plan = self.planner.create_plan(
                request=request,
                project_context=asdict(project_context),
                provider_name=provider_name,
            )

            plan_summary = self.orchestrator.summarize(plan)
            execution_waves = self.orchestrator.create_execution_waves(plan)

            status = (
                EngineeringTaskStatus.WAITING_FOR_INPUT
                if plan.requires_user_input
                else EngineeringTaskStatus.READY
            )

            return EngineeringResult(
                request_id=request.request_id,
                project_id=str(project.id),
                status=status,
                phase=EngineeringPhase.PLANNING,
                summary=plan.summary,
                plan=plan,
                questions=plan.user_questions,
                metadata={
                    "planning_only": True,
                    "execution_enabled": False,
                    "project_context_files": len(
                        project_context.project_structure
                    ),
                    "file_contents_included": include_file_contents,
                    "task_summary": plan_summary,
                    "execution_waves": execution_waves,
                    "max_parallel_tasks": (
                        self.orchestrator.MAX_PARALLEL_TASKS
                    ),
                },
            )

        except (ValueError, TypeError) as exc:
            return EngineeringResult(
                request_id=request.request_id,
                project_id=str(project.id),
                status=EngineeringTaskStatus.FAILED,
                phase=EngineeringPhase.UNDERSTANDING,
                summary="The engineering request could not be validated.",
                errors=[str(exc)],
                metadata={"planning_only": True},
            )

        except Exception as exc:
            return EngineeringResult(
                request_id=request.request_id,
                project_id=str(project.id),
                status=EngineeringTaskStatus.FAILED,
                phase=EngineeringPhase.PLANNING,
                summary="The engineering plan could not be generated.",
                errors=[f"{type(exc).__name__}: {exc}"],
                metadata={"planning_only": True},
            )

    def capabilities(self) -> dict[str, Any]:
        return {
            "phases": [
                "understanding",
                "architecture",
                "planning",
                "development",
                "review",
                "testing",
                "debugging",
                "build",
                "delivery",
            ],
            "supported_modes": [
                EngineeringMode.GUIDED.value,
                EngineeringMode.AUTONOMOUS.value,
            ],
            "available_now": [
                "project_context",
                "request_validation",
                "engineering_planning",
                "dependency_validation",
                "execution_wave_scheduling",
                "task_status_tracking",
            ],
            "not_enabled": [
                "file_modification",
                "code_execution",
                "terminal_commands",
                "build_execution",
                "deployment",
            ],
        }
