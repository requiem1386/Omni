
from django.test import TestCase

from accounts.models import User
from workflows.models import Workflow, WorkflowStep
from workflows.services import (
    WorkflowValidationError,
    WorkflowValidator,
)


class WorkflowValidatorTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="workflow_test_user",
            email="workflow@example.com",
            password="TestPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Test Workflow",
            goal="Test workflow validation",
        )

    def create_step(self, **kwargs):
        defaults = {
            "workflow": self.workflow,
            "name": "Test Step",
            "agent_type": "general",
            "action": "process",
            "instruction": "Process test data",
        }
        defaults.update(kwargs)
        return WorkflowStep.objects.create(**defaults)

    def test_valid_workflow(self):
        self.create_step()

        report = WorkflowValidator.validate(self.workflow)

        self.assertTrue(report["valid"])
        self.assertEqual(report["total_steps"], 1)
        self.assertEqual(report["active_steps"], 1)

    def test_workflow_without_steps_is_invalid(self):
        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])
        self.assertIn(
            "Workflow must contain at least one step.",
            report["errors"],
        )

    def test_empty_title_is_invalid(self):
        self.workflow.title = "   "
        self.workflow.save()

        self.create_step()

        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])
        self.assertTrue(
            any("title" in error.lower() for error in report["errors"])
        )

    def test_empty_goal_is_invalid(self):
        self.workflow.goal = "   "
        self.workflow.save()

        self.create_step()

        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])
        self.assertTrue(
            any("goal" in error.lower() for error in report["errors"])
        )

    def test_unsupported_agent_type_is_invalid(self):
        self.create_step(agent_type="unknown_agent")

        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])
        self.assertTrue(
            any(
                "unsupported agent type" in error.lower()
                for error in report["errors"]
            )
        )

    def test_empty_instruction_is_invalid(self):
        self.create_step(instruction="   ")

        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])

    def test_dependency_inside_same_workflow_is_valid(self):
        first = self.create_step(name="First Step")
        second = self.create_step(name="Second Step")

        second.depends_on.add(first)

        report = WorkflowValidator.validate(self.workflow)

        self.assertTrue(report["valid"], report["errors"])

    def test_circular_dependency_is_invalid(self):
        first = self.create_step(name="First Step")
        second = self.create_step(name="Second Step")

        first.depends_on.add(second)
        second.depends_on.add(first)

        report = WorkflowValidator.validate(self.workflow)

        self.assertFalse(report["valid"])
        self.assertTrue(
            any(
                "circular dependency" in error.lower()
                for error in report["errors"]
            )
        )

    def test_disabled_step_is_not_counted_as_active(self):
        self.create_step(
            status=WorkflowStep.Status.DISABLED,
        )

        report = WorkflowValidator.validate(self.workflow)

        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["active_steps"], 0)

    def test_assert_valid_returns_report(self):
        self.create_step()

        report = WorkflowValidator.assert_valid(self.workflow)

        self.assertTrue(report["valid"])

    def test_assert_valid_raises_for_invalid_workflow(self):
        with self.assertRaises(WorkflowValidationError):
            WorkflowValidator.assert_valid(self.workflow)
