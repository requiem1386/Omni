
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


SUPPORTED_AGENT_TYPES = {
    "general",
    "research",
    "coding",
    "content",
    "creative_studio",
    "social_media",
    "data_analysis",
    "file_management",
    "automation",
    "browser",
    "communication",
}

MAX_PLAN_STEPS = 20
MAX_STEP_DESCRIPTION_LENGTH = 5000
MAX_GOAL_LENGTH = 10000


class PlanValidationError(ValueError):
    """Raised when an execution plan is invalid."""


def _require_string(
    value: Any,
    field_name: str,
    max_length: int,
) -> str:
    if not isinstance(value, str):
        raise PlanValidationError(
            f"{field_name} must be a string."
        )

    value = value.strip()

    if not value:
        raise PlanValidationError(
            f"{field_name} cannot be empty."
        )

    if len(value) > max_length:
        raise PlanValidationError(
            f"{field_name} exceeds maximum length."
        )

    return value


@dataclass(slots=True)
class PlanStep:
    step_id: str
    agent_type: str
    action: str
    description: str

    depends_on: list[str] = field(default_factory=list)

    input_data: dict[str, Any] = field(default_factory=dict)

    requires_confirmation: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanStep:
        if not isinstance(data, dict):
            raise PlanValidationError(
                "Each plan step must be an object."
            )

        step_id = _require_string(
            data.get("step_id"),
            "step_id",
            100,
        )

        agent_type = _require_string(
            data.get("agent_type"),
            "agent_type",
            50,
        )

        if agent_type not in SUPPORTED_AGENT_TYPES:
            raise PlanValidationError(
                f"Unsupported agent type: {agent_type}"
            )

        action = _require_string(
            data.get("action"),
            "action",
            100,
        )

        description = _require_string(
            data.get("description"),
            "description",
            MAX_STEP_DESCRIPTION_LENGTH,
        )

        depends_on = data.get("depends_on", [])

        if not isinstance(depends_on, list):
            raise PlanValidationError(
                "depends_on must be a list."
            )

        if not all(
            isinstance(item, str) and item.strip()
            for item in depends_on
        ):
            raise PlanValidationError(
                "Every dependency must be a non-empty string."
            )

        input_data = data.get("input_data", {})

        if not isinstance(input_data, dict):
            raise PlanValidationError(
                "input_data must be an object."
            )

        requires_confirmation = data.get(
            "requires_confirmation",
            False,
        )

        if not isinstance(requires_confirmation, bool):
            raise PlanValidationError(
                "requires_confirmation must be a boolean."
            )

        return cls(
            step_id=step_id,
            agent_type=agent_type,
            action=action,
            description=description,
            depends_on=depends_on,
            input_data=input_data,
            requires_confirmation=requires_confirmation,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "agent_type": self.agent_type,
            "action": self.action,
            "description": self.description,
            "depends_on": list(self.depends_on),
            "input_data": self.input_data,
            "requires_confirmation": self.requires_confirmation,
        }


@dataclass(slots=True)
class ExecutionPlan:
    goal: str
    summary: str
    steps: list[PlanStep]

    requires_user_input: bool = False

    user_message: str = ""

    version: int = 1

    def validate(self) -> None:
        if not self.goal.strip():
            raise PlanValidationError(
                "Plan goal cannot be empty."
            )

        if len(self.goal) > MAX_GOAL_LENGTH:
            raise PlanValidationError(
                "Plan goal exceeds maximum length."
            )

        if not self.summary.strip():
            raise PlanValidationError(
                "Plan summary cannot be empty."
            )

        if not isinstance(self.steps, list):
            raise PlanValidationError(
                "Plan steps must be a list."
            )

        if not 1 <= len(self.steps) <= MAX_PLAN_STEPS:
            raise PlanValidationError(
                f"A plan must contain between 1 and "
                f"{MAX_PLAN_STEPS} steps."
            )

        if not isinstance(self.requires_user_input, bool):
            raise PlanValidationError(
                "requires_user_input must be a boolean."
            )

        if not isinstance(self.user_message, str):
            raise PlanValidationError(
                "user_message must be a string."
            )

        if self.version != 1:
            raise PlanValidationError(
                "Unsupported execution plan version."
            )

        step_ids = [step.step_id for step in self.steps]

        if len(step_ids) != len(set(step_ids)):
            raise PlanValidationError(
                "Step IDs must be unique."
            )

        known_ids = set(step_ids)

        for step in self.steps:
            if step.agent_type not in SUPPORTED_AGENT_TYPES:
                raise PlanValidationError(
                    f"Unsupported agent type: {step.agent_type}"
                )

            if step.step_id in step.depends_on:
                raise PlanValidationError(
                    f"Step {step.step_id} cannot depend on itself."
                )

            if len(step.depends_on) != len(set(step.depends_on)):
                raise PlanValidationError(
                    f"Step {step.step_id} has duplicate dependencies."
                )

            for dependency in step.depends_on:
                if dependency not in known_ids:
                    raise PlanValidationError(
                        f"Unknown dependency '{dependency}' "
                        f"in step '{step.step_id}'."
                    )

        self._validate_dependency_graph()

    def _validate_dependency_graph(self) -> None:
        graph = {
            step.step_id: step.depends_on
            for step in self.steps
        }

        visited = set()
        active = set()

        def visit(step_id: str) -> None:
            if step_id in active:
                raise PlanValidationError(
                    "Circular dependencies detected."
                )

            if step_id in visited:
                return

            active.add(step_id)

            for dependency in graph[step_id]:
                visit(dependency)

            active.remove(step_id)
            visited.add(step_id)

        for step_id in graph:
            visit(step_id)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> ExecutionPlan:
        if not isinstance(data, dict):
            raise PlanValidationError(
                "Execution plan must be an object."
            )

        raw_steps = data.get("steps")

        if not isinstance(raw_steps, list):
            raise PlanValidationError(
                "Execution plan steps must be a list."
            )

        if len(raw_steps) > MAX_PLAN_STEPS:
            raise PlanValidationError(
                "Too many execution steps."
            )

        plan = cls(
            goal=_require_string(
                data.get("goal"),
                "goal",
                MAX_GOAL_LENGTH,
            ),
            summary=_require_string(
                data.get("summary"),
                "summary",
                5000,
            ),
            steps=[
                PlanStep.from_dict(item)
                for item in raw_steps
            ],
            requires_user_input=data.get(
                "requires_user_input",
                False,
            ),
            user_message=data.get(
                "user_message",
                "",
            ),
            version=data.get("version", 1),
        )

        plan.validate()

        return plan

    def to_dict(self) -> dict[str, Any]:
        self.validate()

        return {
            "version": self.version,
            "goal": self.goal,
            "summary": self.summary,
            "requires_user_input": self.requires_user_input,
            "user_message": self.user_message,
            "steps": [
                step.to_dict()
                for step in self.steps
            ],
        }

