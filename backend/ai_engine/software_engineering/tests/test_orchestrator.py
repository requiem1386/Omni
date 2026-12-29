from unittest import TestCase

from ai_engine.software_engineering.orchestrator import EngineeringOrchestrator
from ai_engine.software_engineering.schemas import (
    EngineeringPlan,
    EngineeringRisk,
    EngineeringTask,
    EngineeringTaskReport,
    EngineeringTaskStatus,
    EngineeringTaskType,
)


class EngineeringOrchestratorTests(TestCase):

    def make_task(self, task_id, dependencies=None):
        return EngineeringTask(
            task_id=task_id,
            title=f"Task {task_id}",
            description=f"Description {task_id}",
            task_type=EngineeringTaskType.ANALYSIS,
            dependencies=dependencies or [],
        )

    def make_plan(self, tasks):
        return EngineeringPlan(
            request_id="request-1",
            project_id="project-1",
            summary="Test plan",
            tasks=tasks,
        )

    def test_independent_tasks_are_grouped_in_waves(self):
        plan = self.make_plan([
            self.make_task(str(index))
            for index in range(6)
        ])

        waves = EngineeringOrchestrator().create_execution_waves(plan)

        self.assertEqual([len(wave) for wave in waves], [4, 2])

    def test_dependencies_are_respected(self):
        plan = self.make_plan([
            self.make_task("a"),
            self.make_task("b", ["a"]),
            self.make_task("c", ["a"]),
            self.make_task("d", ["b", "c"]),
        ])

        waves = EngineeringOrchestrator().create_execution_waves(plan)

        self.assertEqual(waves, [["a"], ["b", "c"], ["d"]])

    def test_completed_tasks_are_not_scheduled_again(self):
        task_a = self.make_task("a")
        task_a.status = EngineeringTaskStatus.COMPLETED

        plan = self.make_plan([
            task_a,
            self.make_task("b", ["a"]),
        ])

        waves = EngineeringOrchestrator().create_execution_waves(plan)

        self.assertEqual(waves, [["b"]])

    def test_apply_reports_updates_task_status(self):
        plan = self.make_plan([
            self.make_task("a"),
        ])

        report = EngineeringTaskReport(
            task_id="a",
            status=EngineeringTaskStatus.COMPLETED,
            summary="Finished successfully.",
        )

        orchestrator = EngineeringOrchestrator()
        orchestrator.apply_reports(plan, [report])

        self.assertEqual(
            plan.tasks[0].status,
            EngineeringTaskStatus.COMPLETED,
        )

    def test_unknown_report_is_rejected(self):
        plan = self.make_plan([
            self.make_task("a"),
        ])

        report = EngineeringTaskReport(
            task_id="unknown",
            status=EngineeringTaskStatus.COMPLETED,
        )

        with self.assertRaises(ValueError):
            EngineeringOrchestrator().apply_reports(plan, [report])

    def test_summary_calculates_completion(self):
        task_a = self.make_task("a")
        task_a.status = EngineeringTaskStatus.COMPLETED

        task_b = self.make_task("b")

        plan = self.make_plan([task_a, task_b])

        summary = EngineeringOrchestrator().summarize(plan)

        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["completed"], 1)
        self.assertEqual(summary["completion_percentage"], 50)
        self.assertFalse(summary["all_completed"])
