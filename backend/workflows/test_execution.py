from unittest.mock import patch

from django.test import TestCase

from accounts.models import User
from workflows.models import (
    Workflow,
    WorkflowStep,
    WorkflowRun,
    WorkflowStepRun,
    WorkflowExecutionLog,
)
from workflows.services.execution import (
    WorkflowExecutionService,
    WorkflowExecutionError,
)


class WorkflowExecutionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="workflow_execution_user",
            email="workflow_execution@example.com",
            password="StrongPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Test Workflow",
            description="Workflow execution test",
            goal="Complete a test workflow",
            status=Workflow.Status.ACTIVE,
        )

        self.step_one = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="First Step",
            agent_type="general",
            action="analyze",
            instruction="Analyze the provided information.",
            input_data={"text": "Test input"},
            order=1,
        )

        self.step_two = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Second Step",
            agent_type="general",
            action="summarize",
            instruction="Summarize the previous result.",
            input_data={},
            order=2,
        )

        self.step_two.depends_on.add(self.step_one)

    def test_build_execution_plan(self):
        plan = WorkflowExecutionService._build_execution_plan(
            self.workflow
        )

        self.assertEqual(len(plan.steps), 2)
        self.assertEqual(
            plan.steps[0].step_id,
            str(self.step_one.pk),
        )
        self.assertEqual(
            plan.steps[1].depends_on,
            [str(self.step_one.pk)],
        )

    def test_build_execution_plan_excludes_disabled_steps(self):
        self.step_two.status = WorkflowStep.Status.DISABLED
        self.step_two.save(update_fields=["status"])

        plan = WorkflowExecutionService._build_execution_plan(
            self.workflow
        )

        self.assertEqual(len(plan.steps), 1)

    def test_execution_requires_active_workflow(self):
        self.workflow.status = Workflow.Status.DRAFT
        self.workflow.save(update_fields=["status"])

        with self.assertRaises(WorkflowExecutionError):
            WorkflowExecutionService.execute(
                workflow=self.workflow,
                user=self.user,
            )

    def test_user_cannot_execute_another_users_workflow(self):
        other_user = User.objects.create_user(
            username="another_workflow_user",
            email="another_workflow@example.com",
            password="StrongPassword123!",
        )

        with self.assertRaises(WorkflowExecutionError):
            WorkflowExecutionService.execute(
                workflow=self.workflow,
                user=other_user,
            )

    def test_context_must_be_dictionary(self):
        with self.assertRaises(WorkflowExecutionError):
            WorkflowExecutionService.execute(
                workflow=self.workflow,
                user=self.user,
                context="invalid",
            )

    def test_persist_completed_execution(self):
        run = WorkflowRun.objects.create(
            workflow=self.workflow,
            user=self.user,
            status=WorkflowRun.Status.RUNNING,
        )

        first_run = WorkflowStepRun.objects.create(
            run=run,
            step=self.step_one,
        )

        second_run = WorkflowStepRun.objects.create(
            run=run,
            step=self.step_two,
        )

        result = {
            "status": "completed",
            "goal": "Complete a test workflow",
            "summary": "Test summary",
            "message": "",
            "plan": {"steps": []},
            "steps": [
                {
                    "step_id": str(self.step_one.pk),
                    "status": "completed",
                    "result": {"answer": "First result"},
                },
                {
                    "step_id": str(self.step_two.pk),
                    "status": "completed",
                    "result": {"answer": "Second result"},
                },
            ],
            "results": {
                str(self.step_one.pk): {"answer": "First result"},
                str(self.step_two.pk): {"answer": "Second result"},
            },
        }

        WorkflowExecutionService._persist_execution_result(
            run=run,
            result=result,
        )

        run.refresh_from_db()
        first_run.refresh_from_db()
        second_run.refresh_from_db()

        self.assertEqual(
            run.status,
            WorkflowRun.Status.COMPLETED,
        )

        self.assertEqual(
            first_run.status,
            WorkflowStepRun.Status.COMPLETED,
        )

        self.assertEqual(
            second_run.status,
            WorkflowStepRun.Status.COMPLETED,
        )

        self.assertIsNotNone(run.completed_at)

    def test_persist_awaiting_confirmation(self):
        run = WorkflowRun.objects.create(
            workflow=self.workflow,
            user=self.user,
            status=WorkflowRun.Status.RUNNING,
        )

        step_run = WorkflowStepRun.objects.create(
            run=run,
            step=self.step_one,
        )

        result = {
            "status": "awaiting_confirmation",
            "goal": "Test",
            "summary": "Test",
            "message": "",
            "plan": {},
            "steps": [
                {
                    "step_id": str(self.step_one.pk),
                    "status": "awaiting_confirmation",
                    "result": {
                        "status": "awaiting_confirmation",
                        "confirmation_id": "confirmation-123",
                        "confirmation_token": "SECRET_TOKEN",
                    },
                },
            ],
            "results": {},
        }

        WorkflowExecutionService._persist_execution_result(
            run=run,
            result=result,
        )

        run.refresh_from_db()
        step_run.refresh_from_db()

        self.assertEqual(
            run.status,
            WorkflowRun.Status.AWAITING_CONFIRMATION,
        )

        self.assertEqual(
            step_run.status,
            WorkflowStepRun.Status.AWAITING_CONFIRMATION,
        )

        self.assertNotIn(
            "confirmation_token",
            str(run.result),
        )

        self.assertNotIn(
            "SECRET_TOKEN",
            str(step_run.result),
        )

    def test_sensitive_values_are_removed_recursively(self):
        data = {
            "normal": "visible",
            "api_key": "SECRET",
            "nested": {
                "password": "SECRET_PASSWORD",
                "safe": "visible",
            },
            "items": [
                {"access_token": "SECRET_TOKEN"},
            ],
        }

        sanitized = WorkflowExecutionService._sanitize(data)

        self.assertEqual(sanitized["normal"], "visible")
        self.assertNotIn("api_key", sanitized)
        self.assertNotIn("password", sanitized["nested"])
        self.assertNotIn("access_token", sanitized["items"][0])

    @patch.object(
        WorkflowExecutionService,
        "_build_agent_core",
    )
    def test_execute_creates_run_and_persists_result(self, mock_core):
        class FakeCore:
            def run(self, **kwargs):
                plan = kwargs["execution_plan"]

                return {
                    "status": "completed",
                    "goal": plan.goal,
                    "summary": plan.summary,
                    "message": "",
                    "plan": plan.to_dict(),
                    "steps": [
                        {
                            "step_id": step.step_id,
                            "agent_type": step.agent_type,
                            "action": step.action,
                            "status": "completed",
                            "result": {"message": "Done"},
                        }
                        for step in plan.steps
                    ],
                    "results": {
                        step.step_id: {"message": "Done"}
                        for step in plan.steps
                    },
                }

        mock_core.return_value = FakeCore()

        run = WorkflowExecutionService.execute(
            workflow=self.workflow,
            user=self.user,
            context={"source": "test"},
        )

        self.assertEqual(
            run.status,
            WorkflowRun.Status.COMPLETED,
        )

        self.assertEqual(
            run.step_runs.count(),
            2,
        )

        self.assertTrue(
            WorkflowExecutionLog.objects.filter(
                run=run,
                event="workflow_started",
            ).exists()
        )

        self.assertTrue(
            WorkflowExecutionLog.objects.filter(
                run=run,
                event="workflow_completed",
            ).exists()
        )

    @patch.object(
        WorkflowExecutionService,
        "_build_agent_core",
    )
    def test_execution_exception_marks_run_failed(self, mock_core):
        class BrokenCore:
            def run(self, **kwargs):
                raise RuntimeError("Internal secret error")

        mock_core.return_value = BrokenCore()

        run = WorkflowExecutionService.execute(
            workflow=self.workflow,
            user=self.user,
        )

        self.assertEqual(
            run.status,
            WorkflowRun.Status.FAILED,
        )

        self.assertEqual(
            run.error_message,
            "Workflow execution failed.",
        )

        self.assertNotIn(
            "Internal secret error",
            run.error_message,
        )