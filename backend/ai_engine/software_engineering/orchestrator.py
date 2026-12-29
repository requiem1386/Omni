from __future__ import annotations

from .schemas import (
    EngineeringPlan,
    EngineeringTask,
    EngineeringTaskReport,
    EngineeringTaskStatus,
)


class EngineeringOrchestrator:
    """
    Dependency-aware task scheduler for software engineering plans.

    This stage prepares execution waves and tracks task states.
    It does not execute code, modify files, or invoke external tools.
    """

    MAX_PARALLEL_TASKS = 4

    def get_ready_tasks(
        self,
        plan: EngineeringPlan,
    ) -> list[EngineeringTask]:
        plan.validate()

        completed_ids = {
            task.task_id
            for task in plan.tasks
            if task.status == EngineeringTaskStatus.COMPLETED
        }

        ready = []

        for task in plan.tasks:
            if task.status not in {
                EngineeringTaskStatus.PENDING,
                EngineeringTaskStatus.READY,
            }:
                continue

            if all(
                dependency in completed_ids
                for dependency in task.dependencies
            ):
                ready.append(task)

        return ready

    def create_execution_waves(
        self,
        plan: EngineeringPlan,
    ) -> list[list[str]]:
        """
        Build dependency-aware execution waves without executing tasks.
        """

        plan.validate()

        tasks = {task.task_id: task for task in plan.tasks}

        completed = {
            task.task_id
            for task in plan.tasks
            if task.status == EngineeringTaskStatus.COMPLETED
        }

        remaining = set(tasks) - completed
        waves: list[list[str]] = []

        while remaining:
            ready = sorted(
                task_id
                for task_id in remaining
                if all(
                    dependency in completed
                    for dependency in tasks[task_id].dependencies
                )
                and tasks[task_id].status
                in {
                    EngineeringTaskStatus.PENDING,
                    EngineeringTaskStatus.READY,
                }
            )

            if not ready:
                break

            wave = ready[:self.MAX_PARALLEL_TASKS]
            waves.append(wave)

            completed.update(wave)
            remaining.difference_update(wave)

        return waves

    def apply_reports(
        self,
        plan: EngineeringPlan,
        reports: list[EngineeringTaskReport],
    ) -> None:
        """
        Update in-memory task statuses from validated task reports.
        """

        task_mapping = {
            task.task_id: task
            for task in plan.tasks
        }

        seen: set[str] = set()

        for report in reports:
            if report.task_id not in task_mapping:
                raise ValueError(
                    f"Unknown task report: {report.task_id}"
                )

            if report.task_id in seen:
                raise ValueError(
                    f"Duplicate task report: {report.task_id}"
                )

            seen.add(report.task_id)

            task_mapping[report.task_id].status = report.status

    def summarize(
        self,
        plan: EngineeringPlan,
    ) -> dict[str, int | bool]:
        statuses = [
            task.status
            for task in plan.tasks
        ]

        completed = statuses.count(EngineeringTaskStatus.COMPLETED)
        failed = statuses.count(EngineeringTaskStatus.FAILED)
        blocked = statuses.count(EngineeringTaskStatus.BLOCKED)

        return {
            "total": len(statuses),
            "completed": completed,
            "failed": failed,
            "blocked": blocked,
            "pending": statuses.count(EngineeringTaskStatus.PENDING),
            "ready": statuses.count(EngineeringTaskStatus.READY),
            "in_progress": statuses.count(
                EngineeringTaskStatus.IN_PROGRESS
            ),
            "completion_percentage": (
                round(completed / len(statuses) * 100)
                if statuses
                else 0
            ),
            "all_completed": bool(statuses)
            and completed == len(statuses),
        }
