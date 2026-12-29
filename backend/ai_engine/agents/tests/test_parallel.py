
from threading import Barrier

from django.test import SimpleTestCase

from ai_engine.agents.core import AgentCore
from ai_engine.agents.registry import AgentRegistry
from ai_engine.agents.schemas import ExecutionPlan, PlanStep


class FakePlanner:
    def __init__(self, plan):
        self.plan = plan

    def create_plan(self, **kwargs):
        return self.plan


def make_step(
    step_id,
    depends_on=None,
    requires_confirmation=False,
):
    return PlanStep(
        step_id=step_id,
        agent_type="general",
        action="general.answer",
        description=f"Execute {step_id}",
        depends_on=depends_on or [],
        requires_confirmation=requires_confirmation,
    )


def make_plan(steps):
    return ExecutionPlan(
        goal="Parallel orchestration test",
        summary="Test dependency-aware parallel execution.",
        steps=steps,
    )


class AgentCoreParallelTests(SimpleTestCase):

    def make_core(self, plan, handler):
        registry = AgentRegistry()

        registry.register(
            name="General",
            agent_type="general",
            description="General test agent",
            handler=handler,
            enabled=True,
            replace=True,
        )

        return AgentCore(
            planner=FakePlanner(plan),
            registry=registry,
        )

    def test_independent_steps_execute_concurrently(self):
        """
        Two independent steps must execute at the same time.
        A barrier makes sequential execution fail this test.
        """

        barrier = Barrier(2)

        def handler(**kwargs):
            step_id = kwargs["step"].step_id

            if step_id in {"step_a", "step_b"}:
                barrier.wait(timeout=5)

            return {
                "message": f"{step_id} completed"
            }

        plan = make_plan([
            make_step("step_a"),
            make_step("step_b"),
        ])

        result = self.make_core(
            plan,
            handler,
        ).run("Execute independent tasks")

        self.assertEqual(result["status"], "completed")

        self.assertEqual(
            [step["status"] for step in result["steps"]],
            ["completed", "completed"],
        )

        self.assertEqual(
            result["results"]["step_a"]["message"],
            "step_a completed",
        )

        self.assertEqual(
            result["results"]["step_b"]["message"],
            "step_b completed",
        )

    def test_dependent_step_waits_for_all_dependencies(self):
        """
        A dependent step must receive results from both
        completed independent steps.
        """

        observed_results = {}

        def handler(**kwargs):
            step_id = kwargs["step"].step_id
            previous_results = kwargs["previous_results"]

            if step_id == "step_c":
                observed_results.update(previous_results)

                self.assertIn("step_a", previous_results)
                self.assertIn("step_b", previous_results)

                return {
                    "message": "Dependent step completed"
                }

            return {
                "message": f"{step_id} result"
            }

        # step_c intentionally appears first.
        plan = make_plan([
            make_step(
                "step_c",
                depends_on=["step_a", "step_b"],
            ),
            make_step("step_a"),
            make_step("step_b"),
        ])

        result = self.make_core(
            plan,
            handler,
        ).run("Execute dependency graph")

        self.assertEqual(result["status"], "completed")

        self.assertEqual(
            observed_results["step_a"]["message"],
            "step_a result",
        )

        self.assertEqual(
            observed_results["step_b"]["message"],
            "step_b result",
        )

        # Reports must preserve original plan order.
        self.assertEqual(
            [step["step_id"] for step in result["steps"]],
            ["step_c", "step_a", "step_b"],
        )

    def test_failure_does_not_stop_independent_steps(self):
        """
        A failed step must not prevent unrelated steps
        from executing.
        """

        executed = []

        def handler(**kwargs):
            step_id = kwargs["step"].step_id
            executed.append(step_id)

            if step_id == "step_a":
                raise RuntimeError("Simulated failure")

            return {
                "message": f"{step_id} completed"
            }

        plan = make_plan([
            make_step("step_a"),
            make_step("step_b"),
            make_step(
                "step_c",
                depends_on=["step_a"],
            ),
        ])

        result = self.make_core(
            plan,
            handler,
        ).run("Test failure isolation")

        reports = {
            step["step_id"]: step
            for step in result["steps"]
        }

        self.assertEqual(
            reports["step_a"]["status"],
            "failed",
        )

        self.assertEqual(
            reports["step_b"]["status"],
            "completed",
        )

        self.assertEqual(
            reports["step_c"]["status"],
            "blocked",
        )

        self.assertIn("step_a", executed)
        self.assertIn("step_b", executed)
        self.assertNotIn("step_c", executed)

        self.assertEqual(
            result["status"],
            "partially_completed",
        )

    def test_confirmation_blocks_dependent_steps(self):
        executed = []

        def handler(**kwargs):
            executed.append(kwargs["step"].step_id)
            return {"message": "completed"}

        plan = make_plan([
            make_step(
                "step_a",
                requires_confirmation=True,
            ),
            make_step(
                "step_b",
                depends_on=["step_a"],
            ),
        ])

        result = self.make_core(
            plan,
            handler,
        ).run("Test confirmation")

        reports = {
            step["step_id"]: step
            for step in result["steps"]
        }

        self.assertEqual(
            reports["step_a"]["status"],
            "awaiting_confirmation",
        )

        self.assertEqual(
            reports["step_b"]["status"],
            "blocked",
        )

        self.assertEqual(executed, [])

        self.assertEqual(
            result["status"],
            "awaiting_confirmation",
        )

    def test_resume_does_not_repeat_completed_steps(self):
        executed = []

        def handler(**kwargs):
            step_id = kwargs["step"].step_id
            executed.append(step_id)

            return {
                "message": f"{step_id} completed"
            }

        plan = make_plan([
            make_step("step_a"),
            make_step(
                "step_b",
                depends_on=["step_a"],
            ),
        ])

        previous_reports = [
            {
                "step_id": "step_a",
                "status": "completed",
                "result": {
                    "message": "Already completed"
                },
            }
        ]

        result = self.make_core(
            plan,
            handler,
        ).run(
            "Resume workflow",
            execution_plan=plan,
            previous_step_reports=previous_reports,
        )

        self.assertEqual(result["status"], "completed")

        self.assertNotIn("step_a", executed)
        self.assertIn("step_b", executed)

        self.assertEqual(
            result["results"]["step_a"]["message"],
            "Already completed",
        )
