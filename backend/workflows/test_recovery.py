
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from workflows.models import (
    Workflow,
    WorkflowRun,
    WorkflowSchedule,
    WorkflowScheduleExecution,
)
from workflows.services.dispatch import _enqueue_workflow_run
from workflows.services.recovery import (
    recover_stale_workflow_dispatches,
)


class WorkflowDispatchRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="recovery_test_user",
            email="recovery@example.com",
            password="TestPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Recovery Test Workflow",
            goal="Test workflow recovery",
            status=Workflow.Status.ACTIVE,
        )

        self.schedule = WorkflowSchedule.objects.create(
            workflow=self.workflow,
            user=self.user,
            name="Recovery Test Schedule",
            frequency=WorkflowSchedule.Frequency.ONCE,
            timezone="UTC",
            run_at=timezone.now() + timedelta(hours=1),
            next_run_at=timezone.now() + timedelta(hours=1),
            is_active=True,
            context={"source": "recovery_test"},
        )

    def create_execution(
        self,
        status=WorkflowScheduleExecution.Status.QUEUED,
        run_status=WorkflowRun.Status.PENDING,
        stale=True,
    ):
        now = timezone.now()

        run = WorkflowRun.objects.create(
            workflow=self.workflow,
            user=self.user,
            status=run_status,
            context={"recovery": True},
        )

        execution = WorkflowScheduleExecution.objects.create(
            schedule=self.schedule,
            scheduled_for=now - timedelta(minutes=10),
            workflow_run=run,
            status=status,
        )

        if stale:
            old_time = now - timedelta(minutes=10)

            WorkflowScheduleExecution.objects.filter(
                pk=execution.pk,
            ).update(
                created_at=old_time,
                dispatch_started_at=old_time,
            )

        else:
            WorkflowScheduleExecution.objects.filter(
                pk=execution.pk,
            ).update(
                created_at=now,
                dispatch_started_at=now,
            )

        execution.refresh_from_db()

        return execution, run

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_recovers_stale_queued_execution(self, mock_delay):
        execution, run = self.create_execution(
            status=WorkflowScheduleExecution.Status.QUEUED,
            stale=True,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 1)
        self.assertEqual(result["failed"], 0)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_called_once_with(str(run.pk))

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_recovers_stale_dispatching_execution(self, mock_delay):
        execution, run = self.create_execution(
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            stale=True,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 1)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_called_once_with(str(run.pk))

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_does_not_recover_fresh_queued_execution(self, mock_delay):
        execution, _ = self.create_execution(
            status=WorkflowScheduleExecution.Status.QUEUED,
            stale=False,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(result["checked"], 0)
        self.assertEqual(result["dispatched"], 0)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.QUEUED,
        )

        mock_delay.assert_not_called()

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_does_not_recover_fresh_dispatching_execution(self, mock_delay):
        execution, _ = self.create_execution(
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            stale=False,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(result["checked"], 0)
        self.assertEqual(result["dispatched"], 0)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHING,
        )

        mock_delay.assert_not_called()

    @patch(
        "workflows.tasks.execute_workflow_run.delay",
        side_effect=RuntimeError("Broker unavailable"),
    )
    def test_enqueue_failure_marks_execution_and_run_failed(
        self,
        mock_delay,
    ):
        execution, run = self.create_execution(
            status=WorkflowScheduleExecution.Status.QUEUED,
            stale=True,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()
        run.refresh_from_db()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 0)
        self.assertEqual(result["failed"], 1)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.FAILED,
        )

        self.assertIn(
            "Broker unavailable",
            execution.error_message,
        )

        self.assertEqual(
            run.status,
            WorkflowRun.Status.FAILED,
        )

        mock_delay.assert_called_once_with(str(run.pk))

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_does_not_enqueue_non_pending_workflow_run(self, mock_delay):
        execution, _ = self.create_execution(
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            run_status=WorkflowRun.Status.RUNNING,
            stale=True,
        )

        result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 0)
        self.assertEqual(result["skipped"], 1)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_not_called()

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_recovery_does_not_dispatch_same_execution_twice(
        self,
        mock_delay,
    ):
        execution, run = self.create_execution(
            status=WorkflowScheduleExecution.Status.QUEUED,
            stale=True,
        )

        first_result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        second_result = recover_stale_workflow_dispatches(
            now=timezone.now(),
            stale_after=timedelta(minutes=5),
        )

        execution.refresh_from_db()

        self.assertEqual(first_result["dispatched"], 1)
        self.assertEqual(second_result["checked"], 0)

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_called_once_with(str(run.pk))

    @patch("workflows.tasks.execute_workflow_run.delay")
    def test_already_claimed_execution_can_be_enqueued(self, mock_delay):
        execution, run = self.create_execution(
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            stale=False,
        )

        result = _enqueue_workflow_run(
            execution_id=execution.pk,
            run_id=run.pk,
            already_claimed=True,
        )

        execution.refresh_from_db()

        self.assertEqual(result, "dispatched")

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_called_once_with(str(run.pk))

    def test_rejects_naive_now(self):
        from datetime import datetime

        with self.assertRaises(ValueError):
            recover_stale_workflow_dispatches(
                now=datetime(2026, 11, 29, 12, 0),
            )

    def test_rejects_non_positive_stale_after(self):
        with self.assertRaises(ValueError):
            recover_stale_workflow_dispatches(
                stale_after=timedelta(seconds=0),
            )

    def test_rejects_invalid_batch_size(self):
        with self.assertRaises(ValueError):
            recover_stale_workflow_dispatches(
                batch_size=0,
            )
