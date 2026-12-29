
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from accounts.models import User

from toolkit.models import (
    Tool,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)

from workflows.models import (
    Workflow,
    WorkflowStep,
    WorkflowRun,
    WorkflowStepRun,
)

from workflows.services.resume import WorkflowResumeService


class WorkflowResumeIntegrationTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="resume_integration_user",
            email="resume_integration@example.com",
            password="StrongPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Three Step Resume Workflow",
            description="Integration test for workflow resumption.",
            goal="Complete a three-step workflow.",
            status=Workflow.Status.ACTIVE,
        )

        self.step_one = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="First Step",
            description="Previously completed step.",
            agent_type="general",
            action="respond",
            instruction="Complete the first step.",
            order=1,
        )

        self.step_two = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Second Step",
            description="Step requiring user confirmation.",
            agent_type="content",
            action="generate",
            instruction="Execute the approved content operation.",
            order=2,
            requires_confirmation=True,
        )

        self.step_three = WorkflowStep.objects.create(
            workflow=self.workflow,
            name="Third Step",
            description="Step after confirmation.",
            agent_type="general",
            action="respond",
            instruction="Complete the final step.",
            order=3,
        )

        self.step_two.depends_on.add(self.step_one)
        self.step_three.depends_on.add(self.step_two)

        self.tool = Tool.objects.create(
            name="content.generate",
            display_name="Generate Content",
            description="Generates content.",
            category="content",
            risk_level="medium",
            is_enabled=True,
            requires_confirmation=True,
        )

        self.execution_log = ToolExecutionLog.objects.create(
            user=self.user,
            tool=self.tool,
            status=ToolExecutionLog.Status.REQUIRES_CONFIRMATION,
            input_data={
                "prompt": "Generate test content.",
            },
            output_data={},
        )

        self.confirmation = ToolExecutionConfirmation.objects.create(
            user=self.user,
            tool=self.tool,
            execution_log=self.execution_log,
            token_hash="c" * 64,
            status=ToolExecutionConfirmation.Status.APPROVED,
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        self.plan = {
            "version": 1,
            "goal": self.workflow.goal,
            "summary": self.workflow.description,
            "requires_user_input": False,
            "user_message": "",
            "steps": [
                {
                    "step_id": str(self.step_one.pk),
                    "agent_type": "general",
                    "action": "respond",
                    "description": "Complete the first step.",
                    "depends_on": [],
                    "input_data": {},
                    "requires_confirmation": False,
                },
                {
                    "step_id": str(self.step_two.pk),
                    "agent_type": "content",
                    "action": "generate",
                    "description": "Execute the approved content operation.",
                    "depends_on": [str(self.step_one.pk)],
                    "input_data": {},
                    "requires_confirmation": True,
                },
                {
                    "step_id": str(self.step_three.pk),
                    "agent_type": "general",
                    "action": "respond",
                    "description": "Complete the final step.",
                    "depends_on": [str(self.step_two.pk)],
                    "input_data": {},
                    "requires_confirmation": False,
                },
            ],
        }

        self.previous_reports = [
            {
                "step_id": str(self.step_one.pk),
                "agent_type": "general",
                "action": "respond",
                "status": "completed",
                "result": {
                    "output": "First step was completed earlier.",
                },
                "reason": "",
            },
            {
                "step_id": str(self.step_two.pk),
                "agent_type": "content",
                "action": "generate",
                "status": "awaiting_confirmation",
                "result": {
                    "status": "awaiting_confirmation",
                    "confirmation_id": str(self.confirmation.pk),
                    "tool": "content.generate",
                },
                "reason": "",
            },
        ]

        self.run = WorkflowRun.objects.create(
            workflow=self.workflow,
            user=self.user,
            status=WorkflowRun.Status.AWAITING_CONFIRMATION,
            context={},
            result={
                "status": "awaiting_confirmation",
                "goal": self.workflow.goal,
                "summary": self.workflow.description,
                "plan": self.plan,
                "steps": self.previous_reports,
                "results": {
                    str(self.step_one.pk): {
                        "output": "First step was completed earlier.",
                    },
                },
                "scheduled_confirmations": [
                    str(self.confirmation.pk),
                ],
            },
        )

        self.first_step_run = WorkflowStepRun.objects.create(
            run=self.run,
            step=self.step_one,
            status=WorkflowStepRun.Status.COMPLETED,
            attempt_count=1,
            result={
                "output": "First step was completed earlier.",
            },
        )

        self.second_step_run = WorkflowStepRun.objects.create(
            run=self.run,
            step=self.step_two,
            status=WorkflowStepRun.Status.AWAITING_CONFIRMATION,
            attempt_count=1,
        )

        self.third_step_run = WorkflowStepRun.objects.create(
            run=self.run,
            step=self.step_three,
            status=WorkflowStepRun.Status.PENDING,
            attempt_count=0,
        )

    @patch(
        "workflows.services.execution.AgentToolkitAdapter.attach_to_registry"
    )
    @patch(
        "workflows.services.execution.AgentToolkitAdapter.execute_approved_confirmation",
        return_value={
            "status": "success",
            "output": "Approved content operation completed.",
        },
    )
    @patch(
        "workflows.services.execution.LLMRouter.generate",
        return_value="Third step completed successfully.",
    )
    @patch(
        "workflows.services.execution.AgentHandlerFactory.register_handlers"
    )
    def test_resume_continues_without_reexecuting_completed_steps(
        self,
        mock_register_handlers,
        mock_generate,
        mock_execute_approved,
        mock_attach,
    ):
        result = WorkflowResumeService.resume(
            run_id=str(self.run.pk),
            confirmation_id=str(self.confirmation.pk),
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.status,
            WorkflowRun.Status.COMPLETED,
        )

        self.assertEqual(
            result["status"],
            WorkflowRun.Status.COMPLETED,
        )

        # The shared builder must register specialist handlers on resume.
        mock_register_handlers.assert_called_once()

        registration_kwargs = mock_register_handlers.call_args.kwargs

        self.assertEqual(
            registration_kwargs["exclude"],
            {"general", "content"},
        )

        self.assertTrue(
            registration_kwargs["preserve_existing"],
        )

        # The approved Toolkit operation executes once.
        mock_execute_approved.assert_called_once_with(
            user=self.user,
            confirmation_id=str(self.confirmation.pk),
        )

        # Previously completed step must not execute again.
        self.first_step_run.refresh_from_db()

        self.assertEqual(
            self.first_step_run.status,
            WorkflowStepRun.Status.COMPLETED,
        )

        self.assertEqual(
            self.first_step_run.attempt_count,
            1,
        )

        # Resumed confirmation step completes.
        self.second_step_run.refresh_from_db()

        self.assertEqual(
            self.second_step_run.status,
            WorkflowStepRun.Status.COMPLETED,
        )

        self.assertEqual(
            self.second_step_run.attempt_count,
            2,
        )

        # Third step executes after the resumed step.
        self.third_step_run.refresh_from_db()

        self.assertEqual(
            self.third_step_run.status,
            WorkflowStepRun.Status.COMPLETED,
        )

        self.assertEqual(
            self.third_step_run.attempt_count,
            1,
        )

        # Only the final General Agent step needs an LLM call.
        mock_generate.assert_called_once()

        completed_count = WorkflowStepRun.objects.filter(
            run=self.run,
            status=WorkflowStepRun.Status.COMPLETED,
        ).count()

        self.assertEqual(completed_count, 3)

        # Confirmation remains approved because its execution is mocked.
        self.confirmation.refresh_from_db()

        self.assertEqual(
            self.confirmation.status,
            ToolExecutionConfirmation.Status.APPROVED,
        )
