from __future__ import annotations

from typing import Any

from ai_engine.agents.planner import AgentPlanner

from .schemas import (
    EngineeringMode,
    EngineeringPhase,
    EngineeringPlan,
    EngineeringRequest,
    EngineeringRisk,
    EngineeringTask,
    EngineeringTaskType,
)


class SoftwareEngineeringPlanner:
    """
    Specialized planning layer for software engineering requests.

    This class only creates and validates plans.
    It never executes AgentCore steps or modifies project files.
    """

    MAX_TASKS = 20

    SYSTEM_INSTRUCTIONS = """
You are OmniAI Software Engineering Planner.

Your responsibility is to plan software engineering work, not execute it.

Create a practical, dependency-aware plan for the user's coding request.

Requirements:
- Understand the existing project before proposing changes.
- Prefer modifying existing architecture over unnecessary rewrites.
- Break work into small, independently verifiable tasks.
- Identify affected files whenever possible.
- Include testing and documentation when relevant.
- Identify security, data-loss, and deployment risks.
- Do not claim that files have been created or modified.
- Do not execute commands, code, tools, or external actions.
- Ask questions only when essential information is missing.
- Never assume that an approval has been granted.
- Keep the plan specific to the supplied project context.

Available task actions:
analysis, architecture, generate_code, write_code, code_review,
debug_code, testing, documentation, integration, build, deployment.
"""

    ACTION_TYPES = {
        "analysis": EngineeringTaskType.ANALYSIS,
        "architecture": EngineeringTaskType.ARCHITECTURE,
        "generate_code": EngineeringTaskType.FILE_CREATE,
        "write_code": EngineeringTaskType.FILE_UPDATE,
        "code_review": EngineeringTaskType.CODE_REVIEW,
        "debug_code": EngineeringTaskType.DEBUGGING,
        "testing": EngineeringTaskType.TESTING,
        "documentation": EngineeringTaskType.DOCUMENTATION,
        "integration": EngineeringTaskType.INTEGRATION,
        "build": EngineeringTaskType.BUILD,
        "deployment": EngineeringTaskType.DEPLOYMENT,
    }

    def __init__(self, planner: AgentPlanner | None = None):
        self.planner = planner or AgentPlanner()

    def create_plan(
        self,
        request: EngineeringRequest,
        project_context: dict[str, Any] | None = None,
        provider_name: str | None = None,
    ) -> EngineeringPlan:
        request.validate()

        safe_context = self._build_safe_context(
            request,
            project_context or {},
        )

        planning_prompt = (
            f"{self.SYSTEM_INSTRUCTIONS}\n\n"
            f"Engineering mode: {request.mode.value}\n"
            f"Current phase: {request.phase.value}\n"
            f"Project ID: {request.project_id}\n"
            f"User constraints: {request.constraints}\n\n"
            f"Engineering goal:\n{request.goal}"
        )

        execution_plan = self.planner.create_plan(
            user_request=planning_prompt,
            context=safe_context,
            provider_name=provider_name,
        )

        tasks = self._convert_tasks(execution_plan.steps)

        result = EngineeringPlan(
            request_id=request.request_id,
            project_id=request.project_id,
            summary=execution_plan.summary,
            tasks=tasks,
            mode=request.mode,
            phase=EngineeringPhase.PLANNING,
            requires_user_input=execution_plan.requires_user_input,
            user_questions=(
                [execution_plan.user_message]
                if execution_plan.requires_user_input
                and execution_plan.user_message
                else []
            ),
            metadata={
                "source": "software_engineering_planner",
                "planning_only": True,
                "generic_plan_version": execution_plan.version,
            },
        )

        result.validate()
        return result

    def _build_safe_context(
        self,
        request: EngineeringRequest,
        project_context: dict[str, Any],
    ) -> dict[str, Any]:
        allowed_fields = {
            "project_name",
            "description",
            "detected_languages",
            "detected_frameworks",
            "project_structure",
            "user_constraints",
        }

        safe_project_context = {
            key: project_context[key]
            for key in allowed_fields
            if key in project_context
        }

        return {
            "conversation_summary": "",
            "user_preferences": {
                "engineering_mode": request.mode.value,
                "constraints": request.constraints[:100],
            },
            "available_capabilities": [
                "software_architecture",
                "code_generation",
                "code_review",
                "debugging",
                "testing",
                "documentation",
                "multi_file_development",
            ],
            "previous_results": [],
            "project_context": safe_project_context,
        }

    def _convert_tasks(self, steps: list[Any]) -> list[EngineeringTask]:
        tasks: list[EngineeringTask] = []

        for step in steps[:self.MAX_TASKS]:
            action = str(getattr(step, "action", "analysis")).lower()
            description = str(getattr(step, "description", "")).strip()
            title = description.splitlines()[0][:120] if description else action

            task_type = self.ACTION_TYPES.get(
                action,
                EngineeringTaskType.ANALYSIS,
            )

            requires_approval = bool(
                getattr(step, "requires_confirmation", False)
            )

            risk = (
                EngineeringRisk.HIGH
                if requires_approval
                else EngineeringRisk.LOW
            )

            tasks.append(
                EngineeringTask(
                    title=title or "Engineering task",
                    description=description or "Analyze the requested work.",
                    task_type=task_type,
                    task_id=str(getattr(step, "step_id", "")),
                    dependencies=list(
                        getattr(step, "depends_on", []) or []
                    ),
                    assigned_agent=str(
                        getattr(step, "agent_type", "coding")
                    ),
                    risk=risk,
                    requires_approval=requires_approval,
                    metadata={
                        "source_action": action,
                        "planning_only": True,
                    },
                )
            )

        return tasks
