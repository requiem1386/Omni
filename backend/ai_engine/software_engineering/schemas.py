from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import uuid4


class EngineeringMode(StrEnum):
    GUIDED = "guided"
    AUTONOMOUS = "autonomous"


class EngineeringPhase(StrEnum):
    UNDERSTANDING = "understanding"
    ARCHITECTURE = "architecture"
    PLANNING = "planning"
    DEVELOPMENT = "development"
    REVIEW = "review"
    TESTING = "testing"
    DEBUGGING = "debugging"
    BUILD = "build"
    DELIVERY = "delivery"


class EngineeringTaskStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    WAITING_FOR_INPUT = "waiting_for_input"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class EngineeringTaskType(StrEnum):
    ANALYSIS = "analysis"
    ARCHITECTURE = "architecture"
    FILE_CREATE = "file_create"
    FILE_UPDATE = "file_update"
    FILE_DELETE = "file_delete"
    CODE_REVIEW = "code_review"
    DEBUGGING = "debugging"
    TESTING = "testing"
    DOCUMENTATION = "documentation"
    BUILD = "build"
    DEPLOYMENT = "deployment"
    INTEGRATION = "integration"


class EngineeringRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(slots=True)
class ProjectContext:
    project_id: str
    project_name: str
    project_root: str
    description: str = ""
    detected_languages: list[str] = field(default_factory=list)
    detected_frameworks: list[str] = field(default_factory=list)
    project_structure: list[str] = field(default_factory=list)
    relevant_files: dict[str, str] = field(default_factory=dict)
    user_constraints: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EngineeringRequest:
    goal: str
    project_id: str
    mode: EngineeringMode = EngineeringMode.GUIDED
    phase: EngineeringPhase = EngineeringPhase.UNDERSTANDING
    constraints: list[str] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    request_id: str = field(default_factory=lambda: str(uuid4()))

    def validate(self) -> None:
        if not isinstance(self.goal, str) or not self.goal.strip():
            raise ValueError("Engineering goal cannot be empty.")

        if len(self.goal) > 10000:
            raise ValueError("Engineering goal exceeds the maximum length.")

        if not isinstance(self.project_id, str) or not self.project_id.strip():
            raise ValueError("A project ID is required.")

        if len(self.constraints) > 100:
            raise ValueError("Too many project constraints.")


@dataclass(slots=True)
class EngineeringTask:
    title: str
    description: str
    task_type: EngineeringTaskType
    task_id: str = field(default_factory=lambda: str(uuid4()))
    dependencies: list[str] = field(default_factory=list)
    affected_files: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    assigned_agent: str = "coding"
    risk: EngineeringRisk = EngineeringRisk.LOW
    requires_approval: bool = False
    status: EngineeringTaskStatus = EngineeringTaskStatus.PENDING
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EngineeringPlan:
    request_id: str
    project_id: str
    summary: str
    tasks: list[EngineeringTask]
    plan_id: str = field(default_factory=lambda: str(uuid4()))
    mode: EngineeringMode = EngineeringMode.GUIDED
    phase: EngineeringPhase = EngineeringPhase.PLANNING
    requires_user_input: bool = False
    user_questions: list[str] = field(default_factory=list)
    architecture: dict[str, Any] = field(default_factory=dict)
    assumptions: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    created_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.request_id or not self.project_id:
            raise ValueError("Plan must reference a request and a project.")

        if len(self.tasks) > 100:
            raise ValueError("Plan exceeds the maximum task count.")

        task_ids = {task.task_id for task in self.tasks}
        if len(task_ids) != len(self.tasks):
            raise ValueError("Task IDs must be unique.")

        for task in self.tasks:
            if not task.title.strip() or not task.description.strip():
                raise ValueError("Every task needs a title and description.")

            if task.task_id in task.dependencies:
                raise ValueError("A task cannot depend on itself.")

            unknown = set(task.dependencies) - task_ids
            if unknown:
                raise ValueError(
                    f"Task '{task.task_id}' has unknown dependencies."
                )

        self._validate_dependency_graph()

    def _validate_dependency_graph(self) -> None:
        tasks = {task.task_id: task for task in self.tasks}
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visiting:
                raise ValueError("Plan contains a dependency cycle.")

            if task_id in visited:
                return

            visiting.add(task_id)

            for dependency in tasks[task_id].dependencies:
                visit(dependency)

            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in tasks:
            visit(task_id)


@dataclass(slots=True)
class EngineeringTaskReport:
    task_id: str
    status: EngineeringTaskStatus
    summary: str = ""
    changed_files: list[str] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    requires_approval: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EngineeringResult:
    request_id: str
    project_id: str
    status: EngineeringTaskStatus
    phase: EngineeringPhase
    summary: str = ""
    plan: EngineeringPlan | None = None
    reports: list[EngineeringTaskReport] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
