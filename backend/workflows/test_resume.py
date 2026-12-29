
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient

from accounts.models import User

from toolkit.models import (
    Tool,
    ToolExecutionLog,
    ToolExecutionConfirmation,
    ToolPermission,
)

from workflows.models import (
    Workflow,
    WorkflowStep,
    WorkflowRun,
    WorkflowStepRun,
)

from workflows.services.resume import WorkflowResumeService


class WorkflowResumeAPITests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="workflow_resume_user",
            email="workflow_resume@example.com",
            password="StrongPassword123!",
        )

        self.other_user = User.objects.create_user(
            username="workflow_resume_other",
            email="workflow_resume_other@example.com",
            password="StrongPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Confirmation Workflow",
            goal="Execute a confirmed workflow",
            status=Workflow.Status.ACTIVE,
        )

        self.step = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Publish Content",
            agent_type="content",
            action="generate",
            instruction="Generate content.",
            order=1,
            requires_confirmation=True,
        )

        self.run = WorkflowRun.objects.create(
            workflow=self.workflow,
            user=self.user,
            status=WorkflowRun.Status.AWAITING_CONFIRMATION,
            result={
                "status": "awaiting_confirmation",
                "plan": {
                    "version": 1,
                    "goal": "Execute a confirmed workflow",
                    "summary": "Confirmation workflow",
                    "requires_user_input": False,
                    "user_message": "",
                    "steps": [
                        {
                            "step_id": str(self.step.pk),
                            "agent_type": "content",
                            "action": "generate",
                            "description": "Generate content.",
                            "depends_on": [],
                            "input_data": {},
                            "requires_confirmation": True,
                        }
                    ],
                },
                "steps": [
                    {
                        "step_id": str(self.step.pk),
                        "agent_type": "content",
                        "action": "generate",
                        "status": "awaiting_confirmation",
                        "result": {
                            "status": "awaiting_confirmation",
                            "confirmation_id": "",
                        },
                    }
                ],
                "results": {},
            },
        )

        self.step_run = WorkflowStepRun.objects.create(
            run=self.run,
            step=self.step,
            status=WorkflowStepRun.Status.AWAITING_CONFIRMATION,
        )

        self.tool = Tool.objects.create(
            name="content.generate",
            display_name="Generate Content",
            description="Generates content.",
            category="content",
            risk_level="medium",
            is_enabled=True,
            requires_confirmation=True,
        )

        ToolPermission.objects.create(
            user=self.user,
            tool=self.tool,
            permission=ToolPermission.PermissionLevel.ALLOWED,
        )

        self.execution_log = ToolExecutionLog.objects.create(
            user=self.user,
            tool=self.tool,
            status=ToolExecutionLog.Status.REQUIRES_CONFIRMATION,
            input_data={},
            output_data={},
        )

        self.confirmation = ToolExecutionConfirmation.objects.create(
            user=self.user,
            tool=self.tool,
            execution_log=self.execution_log,
            token_hash="a" * 64,
            status=ToolExecutionConfirmation.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        self.run.result["steps"][0]["result"]["confirmation_id"] = str(
            self.confirmation.pk
        )

        self.run.save(update_fields=["result"])

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    @patch(
        "workflows.views.resume_workflow_after_confirmation.delay"
    )
    def test_owner_can_approve_confirmation(self, mock_delay):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                (
                    f"/api/workflows/runs/{self.run.pk}/"
                    f"confirmations/{self.confirmation.pk}/decision/"
                ),
                {"decision": "approve"},
                format="json",
            )

        self.assertEqual(response.status_code, 202)

        self.confirmation.refresh_from_db()
        self.run.refresh_from_db()

        self.assertEqual(
            self.confirmation.status,
            ToolExecutionConfirmation.Status.APPROVED,
        )

        self.assertIn(
            str(self.confirmation.pk),
            self.run.result["scheduled_confirmations"],
        )

        mock_delay.assert_called_once_with(
            str(self.run.pk),
            str(self.confirmation.pk),
        )

    @patch(
        "workflows.views.resume_workflow_after_confirmation.delay"
    )
    def test_duplicate_approval_does_not_schedule_twice(self, mock_delay):
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(
                (
                    f"/api/workflows/runs/{self.run.pk}/"
                    f"confirmations/{self.confirmation.pk}/decision/"
                ),
                {"decision": "approve"},
                format="json",
            )

            second = self.client.post(
                (
                    f"/api/workflows/runs/{self.run.pk}/"
                    f"confirmations/{self.confirmation.pk}/decision/"
                ),
                {"decision": "approve"},
                format="json",
            )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 409)

        mock_delay.assert_called_once_with(
            str(self.run.pk),
            str(self.confirmation.pk),
        )

    def test_another_user_cannot_approve(self):
        self.client.force_authenticate(user=self.other_user)

        response = self.client.post(
            (
                f"/api/workflows/runs/{self.run.pk}/"
                f"confirmations/{self.confirmation.pk}/decision/"
            ),
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        self.confirmation.refresh_from_db()

        self.assertEqual(
            self.confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

    def test_invalid_decision_is_rejected(self):
        response = self.client.post(
            (
                f"/api/workflows/runs/{self.run.pk}/"
                f"confirmations/{self.confirmation.pk}/decision/"
            ),
            {"decision": "maybe"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_confirmation_must_belong_to_run(self):
        other_tool_log = ToolExecutionLog.objects.create(
            user=self.user,
            tool=self.tool,
            status=ToolExecutionLog.Status.REQUIRES_CONFIRMATION,
            input_data={},
            output_data={},
        )

        other_confirmation = ToolExecutionConfirmation.objects.create(
            user=self.user,
            tool=self.tool,
            execution_log=other_tool_log,
            token_hash="b" * 64,
            status=ToolExecutionConfirmation.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        response = self.client.post(
            (
                f"/api/workflows/runs/{self.run.pk}/"
                f"confirmations/{other_confirmation.pk}/decision/"
            ),
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        other_confirmation.refresh_from_db()

        self.assertEqual(
            other_confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )


class WorkflowResumeServiceTests(TestCase):

    def test_resume_skips_run_that_is_not_waiting(self):
        user = User.objects.create_user(
            username="workflow_skip_user",
            email="workflow_skip@example.com",
            password="StrongPassword123!",
        )

        workflow = Workflow.objects.create(
            user=user,
            title="Completed Workflow",
            goal="Already completed",
            status=Workflow.Status.ACTIVE,
        )

        run = WorkflowRun.objects.create(
            workflow=workflow,
            user=user,
            status=WorkflowRun.Status.COMPLETED,
        )

        result = WorkflowResumeService.resume(
            run_id=str(run.pk),
            confirmation_id="00000000-0000-0000-0000-000000000001",
        )

        self.assertEqual(result["status"], "skipped")

