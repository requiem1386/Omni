
from collections import defaultdict

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES
from workflows.models import Workflow, WorkflowStep


class WorkflowValidationError(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("Workflow validation failed.")


class WorkflowValidator:
    """
    Validates workflow definitions before execution.
    """

    @classmethod
    def validate(cls, workflow):
        if not isinstance(workflow, Workflow):
            raise TypeError("workflow must be a Workflow instance.")

        errors = []

        if not workflow.title.strip():
            errors.append("Workflow title cannot be empty.")

        if not workflow.goal.strip():
            errors.append("Workflow goal cannot be empty.")

        steps = list(
            WorkflowStep.objects.filter(workflow=workflow)
            .prefetch_related("depends_on")
            .order_by("order", "created_at")
        )

        if not steps:
            errors.append("Workflow must contain at least one step.")

        step_map = {step.id: step for step in steps}
        graph = defaultdict(list)

        for step in steps:
            if not step.name.strip():
                errors.append(
                    f"Step {step.id}: name cannot be empty."
                )

            if not step.agent_type.strip():
                errors.append(
                    f"Step {step.name}: agent_type cannot be empty."
                )
            elif step.agent_type not in SUPPORTED_AGENT_TYPES:
                errors.append(
                    f"Step {step.name}: unsupported agent type "
                    f"'{step.agent_type}'."
                )

            if not step.action.strip():
                errors.append(
                    f"Step {step.name}: action cannot be empty."
                )

            if not step.instruction.strip():
                errors.append(
                    f"Step {step.name}: instruction cannot be empty."
                )

            if step.input_data is None or not isinstance(
                step.input_data, dict
            ):
                errors.append(
                    f"Step {step.name}: input_data must be a dictionary."
                )

            if step.status == WorkflowStep.Status.DISABLED:
                continue

            for dependency in step.depends_on.all():
                if dependency.workflow_id != workflow.id:
                    errors.append(
                        f"Step {step.name}: dependency "
                        f"'{dependency.name}' belongs to another workflow."
                    )
                    continue

                if dependency.id not in step_map:
                    errors.append(
                        f"Step {step.name}: dependency "
                        f"'{dependency.name}' is not part of this workflow."
                    )
                    continue

                if dependency.status == WorkflowStep.Status.DISABLED:
                    errors.append(
                        f"Step {step.name}: depends on disabled step "
                        f"'{dependency.name}'."
                    )

                graph[step.id].append(dependency.id)

        cycle = cls._find_cycle(graph, step_map)

        if cycle:
            cycle_names = [
                step_map[step_id].name for step_id in cycle
            ]
            errors.append(
                "Circular dependency detected: "
                + " -> ".join(cycle_names)
            )

        return {
            "valid": not errors,
            "errors": errors,
            "workflow_id": str(workflow.id),
            "total_steps": len(steps),
            "active_steps": sum(
                step.status == WorkflowStep.Status.ACTIVE
                for step in steps
            ),
        }

    @classmethod
    def assert_valid(cls, workflow):
        report = cls.validate(workflow)

        if not report["valid"]:
            raise WorkflowValidationError(report["errors"])

        return report

    @staticmethod
    def _find_cycle(graph, step_map):
        WHITE = 0
        GRAY = 1
        BLACK = 2

        colors = {
            step_id: WHITE for step_id in step_map
        }

        stack = []

        def visit(step_id):
            colors[step_id] = GRAY
            stack.append(step_id)

            for dependency_id in graph.get(step_id, []):
                color = colors.get(dependency_id, WHITE)

                if color == GRAY:
                    cycle_start = stack.index(dependency_id)
                    return stack[cycle_start:] + [dependency_id]

                if color == WHITE:
                    result = visit(dependency_id)

                    if result:
                        return result

            stack.pop()
            colors[step_id] = BLACK
            return None

        for step_id in step_map:
            if colors[step_id] == WHITE:
                result = visit(step_id)

                if result:
                    return result

        return None
