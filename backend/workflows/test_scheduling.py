
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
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
from workflows.services.scheduling import (
    WorkflowScheduleError,
    calculate_next_run_at,
    initialize_schedule,
)
from workflows.services.dispatch import (
    dispatch_due_workflow_schedules,
    _process_due_schedule,
)


class WorkflowScheduleCalculationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="schedule_test_user",
            email="schedule@example.com",
            password="TestPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Schedule Test Workflow",
            goal="Test workflow scheduling",
            status=Workflow.Status.ACTIVE,
        )

    def create_schedule(self, **kwargs):
        defaults = {
            "workflow": self.workflow,
            "user": self.user,
            "name": "Test Schedule",
            "frequency": WorkflowSchedule.Frequency.DAILY,
            "timezone": "Asia/Tehran",
            "local_time": time(9, 30),
            "start_date": date(2026, 11, 29),
            "context": {"source": "test"},
        }
        defaults.update(kwargs)

        return WorkflowSchedule.objects.create(**defaults)

    def test_daily_schedule_calculates_next_run(self):
        schedule = self.create_schedule()

        after = datetime(
            2026, 11, 29, 8, 0,
            tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertEqual(
            result,
            datetime(
                2026, 11, 29, 9, 30,
                tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
            ),
        )

    def test_daily_schedule_moves_to_next_day(self):
        schedule = self.create_schedule()

        after = datetime(
            2026, 11, 29, 10, 0,
            tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertEqual(result.date(), date(2026, 11, 30))
        self.assertEqual(result.hour, 9)
        self.assertEqual(result.minute, 30)

    def test_weekly_schedule_uses_selected_weekdays(self):
        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.WEEKLY,
            weekdays=[0],
        )

        after = datetime(
            2026, 11, 29, 8, 0,
            tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertEqual(result.date(), date(2026, 11, 30))
        self.assertEqual(result.weekday(), 0)

    def test_weekly_schedule_rejects_invalid_weekdays(self):
        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.WEEKLY,
            weekdays=[7],
        )

        with self.assertRaises(WorkflowScheduleError):
            calculate_next_run_at(schedule)

    def test_monthly_schedule_calculates_requested_day(self):
        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.MONTHLY,
            day_of_month=15,
        )

        after = datetime(
            2026, 11, 29, 8, 0,
            tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertEqual(result.date(), date(2026, 12, 15))

    def test_monthly_schedule_clamps_day_to_month_end(self):
        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.MONTHLY,
            day_of_month=31,
            start_date=date(2026, 2, 1),
        )

        after = datetime(
            2026, 2, 1, 0, 0,
            tzinfo=dt_timezone.utc,
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertEqual(result.date(), date(2026, 2, 28))

    def test_once_schedule_returns_future_run(self):
        run_at = timezone.now() + timedelta(hours=2)

        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.ONCE,
            run_at=run_at,
            local_time=None,
        )

        result = calculate_next_run_at(
            schedule,
            after=timezone.now(),
        )

        self.assertEqual(result, run_at)

    def test_once_schedule_returns_none_after_execution_time(self):
        run_at = timezone.now() - timedelta(hours=1)

        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.ONCE,
            run_at=run_at,
            local_time=None,
        )

        result = calculate_next_run_at(
            schedule,
            after=timezone.now(),
        )

        self.assertIsNone(result)

    def test_naive_reference_datetime_is_rejected(self):
        schedule = self.create_schedule()

        with self.assertRaises(WorkflowScheduleError):
            calculate_next_run_at(
                schedule,
                after=datetime(2026, 11, 29, 8, 0),
            )

    def test_invalid_timezone_is_rejected(self):
        schedule = self.create_schedule(
            timezone="Invalid/Timezone",
        )

        with self.assertRaises(WorkflowScheduleError):
            calculate_next_run_at(schedule)

    def test_recurring_schedule_requires_local_time(self):
        schedule = self.create_schedule(
            local_time=None,
        )

        with self.assertRaises(WorkflowScheduleError):
            calculate_next_run_at(schedule)

    def test_schedule_end_date_stops_future_runs(self):
        schedule = self.create_schedule(
            start_date=date(2026, 11, 29),
            end_date=date(2026, 11, 29),
        )

        after = datetime(
            2026, 11, 29, 10, 0,
            tzinfo=dt_timezone(timedelta(hours=3, minutes=30)),
        )

        result = calculate_next_run_at(
            schedule,
            after=after,
        )

        self.assertIsNone(result)

    def test_initialize_schedule_saves_next_run(self):
        schedule = self.create_schedule()

        result = initialize_schedule(schedule)

        schedule.refresh_from_db()

        self.assertIsNotNone(result)
        self.assertEqual(schedule.next_run_at, result)
        self.assertTrue(schedule.is_active)

    def test_initialize_schedule_deactivates_expired_schedule(self):
        schedule = self.create_schedule(
            frequency=WorkflowSchedule.Frequency.ONCE,
            run_at=timezone.now() - timedelta(hours=1),
            local_time=None,
        )

        result = initialize_schedule(schedule)

        schedule.refresh_from_db()

        self.assertIsNone(result)
        self.assertIsNone(schedule.next_run_at)
        self.assertFalse(schedule.is_active)


class WorkflowScheduleDispatchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="dispatch_test_user",
            email="dispatch@example.com",
            password="TestPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Dispatch Test Workflow",
            goal="Test scheduled dispatch",
            status=Workflow.Status.ACTIVE,
        )

    def create_due_schedule(self, **kwargs):
        scheduled_for = timezone.now() - timedelta(minutes=2)

        defaults = {
            "workflow": self.workflow,
            "user": self.user,
            "name": "Due Schedule",
            "frequency": WorkflowSchedule.Frequency.ONCE,
            "timezone": "UTC",
            "run_at": scheduled_for,
            "next_run_at": scheduled_for,
            "context": {"test": True},
            "is_active": True,
        }

        defaults.update(kwargs)

        schedule = WorkflowSchedule.objects.create(**defaults)

        return schedule, scheduled_for

    def test_due_schedule_creates_workflow_run(self):
        schedule, scheduled_for = self.create_due_schedule()

        with patch(
            "workflows.tasks.execute_workflow_run.delay"
        ) as mock_delay:
            with self.captureOnCommitCallbacks(execute=True):
                result = _process_due_schedule(
                    schedule.pk,
                    scheduled_for,
                )

        self.assertEqual(result, "dispatched")

        execution = WorkflowScheduleExecution.objects.get(
            schedule=schedule,
            scheduled_for=scheduled_for,
        )

        self.assertIsNotNone(execution.workflow_run)

        execution.workflow_run.refresh_from_db()

        self.assertEqual(
            execution.workflow_run.status,
            WorkflowRun.Status.PENDING,
        )

        self.assertEqual(
            execution.workflow_run.context,
            {"test": True},
        )

        execution.refresh_from_db()

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.DISPATCHED,
        )

        mock_delay.assert_called_once_with(
            str(execution.workflow_run.pk)
        )

    def test_due_schedule_advances_next_run(self):
        schedule, scheduled_for = self.create_due_schedule(
            frequency=WorkflowSchedule.Frequency.DAILY,
            run_at=None,
            local_time=time(9, 30),
            timezone="UTC",
        )

        with patch(
            "workflows.tasks.execute_workflow_run.delay"
        ):
            with self.captureOnCommitCallbacks(execute=True):
                result = _process_due_schedule(
                    schedule.pk,
                    timezone.now(),
                )

        self.assertEqual(result, "dispatched")

        schedule.refresh_from_db()

        self.assertIsNotNone(schedule.last_run_at)
        self.assertEqual(schedule.last_run_at, scheduled_for)
        self.assertIsNotNone(schedule.next_run_at)
        self.assertTrue(schedule.next_run_at > scheduled_for)

    def test_duplicate_occurrence_is_not_created(self):
        schedule, scheduled_for = self.create_due_schedule()

        WorkflowScheduleExecution.objects.create(
            schedule=schedule,
            scheduled_for=scheduled_for,
            status=WorkflowScheduleExecution.Status.QUEUED,
        )

        result = _process_due_schedule(
            schedule.pk,
            timezone.now(),
        )

        self.assertEqual(result, "duplicate")

        self.assertEqual(
            WorkflowScheduleExecution.objects.filter(
                schedule=schedule,
                scheduled_for=scheduled_for,
            ).count(),
            1,
        )

    def test_inactive_workflow_fails_schedule_execution(self):
        self.workflow.status = Workflow.Status.PAUSED
        self.workflow.save(update_fields=["status"])

        schedule, scheduled_for = self.create_due_schedule()

        result = _process_due_schedule(
            schedule.pk,
            timezone.now(),
        )

        self.assertEqual(result, "failed")

        execution = WorkflowScheduleExecution.objects.get(
            schedule=schedule,
            scheduled_for=scheduled_for,
        )

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.FAILED,
        )

        self.assertEqual(
            execution.error_message,
            "Workflow is not active.",
        )

        self.assertIsNone(execution.workflow_run)

    def test_celery_enqueue_failure_marks_execution_and_run_failed(self):
        schedule, scheduled_for = self.create_due_schedule()

        with patch(
            "workflows.tasks.execute_workflow_run.delay",
            side_effect=RuntimeError("Broker unavailable"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                result = _process_due_schedule(
                    schedule.pk,
                    timezone.now(),
                )

        self.assertEqual(result, "dispatched")

        execution = WorkflowScheduleExecution.objects.get(
            schedule=schedule,
            scheduled_for=scheduled_for,
        )

        execution.refresh_from_db()
        run = execution.workflow_run
        run.refresh_from_db()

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

    def test_dispatcher_reports_due_schedule(self):
        schedule, _ = self.create_due_schedule()

        with patch(
            "workflows.tasks.execute_workflow_run.delay"
        ):
            with self.captureOnCommitCallbacks(execute=True):
                result = dispatch_due_workflow_schedules(
                    now=timezone.now(),
                )

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 1)
        self.assertEqual(result["failed"], 0)

        self.assertTrue(
            WorkflowScheduleExecution.objects.filter(
                schedule=schedule,
            ).exists()
        )

    def test_inactive_schedule_is_not_dispatched(self):
        schedule, _ = self.create_due_schedule(
            is_active=False,
        )

        result = dispatch_due_workflow_schedules(
            now=timezone.now(),
        )

        self.assertEqual(result["checked"], 0)
        self.assertEqual(result["dispatched"], 0)

        self.assertFalse(
            WorkflowScheduleExecution.objects.filter(
                schedule=schedule,
            ).exists()
        )

    def test_dispatcher_counts_enqueue_failure_as_failed(self):
        schedule, scheduled_for = self.create_due_schedule()

        with patch(
            "workflows.tasks.execute_workflow_run.delay",
            side_effect=RuntimeError("Broker unavailable"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                result = dispatch_due_workflow_schedules(
                    now=timezone.now(),
                )

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["dispatched"], 0)
        self.assertEqual(result["failed"], 1)

        execution = WorkflowScheduleExecution.objects.get(
            schedule=schedule,
            scheduled_for=scheduled_for,
        )

        self.assertEqual(
            execution.status,
            WorkflowScheduleExecution.Status.FAILED,
        )

        execution.workflow_run.refresh_from_db()

        self.assertEqual(
            execution.workflow_run.status,
            WorkflowRun.Status.FAILED,
        )

