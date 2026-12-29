from django.test import SimpleTestCase

from ai_engine.agents.schemas import (
    ExecutionPlan,
    PlanStep,
    PlanValidationError,
)


class ExecutionPlanTests(SimpleTestCase):

    def make_plan(self):
        return ExecutionPlan(
            goal="Create a professional website",
            summary="Build a website using available tools.",
            steps=[
                PlanStep(
                    step_id="step_1",
                    agent_type="coding",
                    action="coding.generate",
                    description="Generate website code.",
                    input_data={
                        "language": "python",
                    },
                ),
            ],
        )

    def test_to_dict_includes_goal(self):
        plan = self.make_plan()

        result = plan.to_dict()

        self.assertEqual(
            result["goal"],
            "Create a professional website",
        )

    def test_plan_round_trip(self):
        original = self.make_plan()

        serialized = original.to_dict()
        restored = ExecutionPlan.from_dict(serialized)

        self.assertEqual(restored.goal, original.goal)
        self.assertEqual(restored.summary, original.summary)
        self.assertEqual(len(restored.steps), 1)
        self.assertEqual(
            restored.steps[0].action,
            "coding.generate",
        )
        self.assertEqual(
            restored.steps[0].input_data,
            {"language": "python"},
        )

    def test_invalid_goal_is_rejected(self):
        data = self.make_plan().to_dict()
        data["goal"] = ""

        with self.assertRaises(PlanValidationError):
            ExecutionPlan.from_dict(data)

    def test_invalid_dependency_is_rejected(self):
        data = self.make_plan().to_dict()
        data["steps"][0]["depends_on"] = ["unknown_step"]

        with self.assertRaises(PlanValidationError):
            ExecutionPlan.from_dict(data)