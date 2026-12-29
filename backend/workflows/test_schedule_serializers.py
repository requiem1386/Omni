from datetime import time, timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from workflows.models import Workflow, WorkflowSchedule
from workflows.serializers import WorkflowScheduleSerializer


class WorkflowScheduleSerializerTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="schedule_serializer_user",
            email="schedule_serializer@example.com",
            password="TestPassword123!",
        )

        self.workflow = Workflow.objects.create(
            user=self.user,
            title="Serializer Test Workflow",
            goal="Test schedule serializer validation",
            status=Workflow.Status.ACTIVE,
        )

    def valid_daily_data(self, **overrides):
        data = {
            "name": "Daily Schedule",
            "frequency": WorkflowSchedule.Frequency.DAILY,
            "timezone": "Asia/Tehran",
            "local_time": "09:30:00",
            "context": {"source": "test"},
        }
        data.update(overrides)
        return data

    def create_daily_schedule(self):
        return WorkflowSchedule.objects.create(
            workflow=self.workflow,
            user=self.user,
            name="Existing Schedule",
            frequency=WorkflowSchedule.Frequency.DAILY,
            timezone="Asia/Tehran",
            local_time=time(9, 30),
            context={"source": "test"},
        )

    def test_valid_daily_schedule(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data()
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_context_must_be_dictionary(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(context=["invalid"])
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("context", serializer.errors)

    def test_invalid_timezone_is_rejected(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(timezone="Invalid/Timezone")
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("timezone", serializer.errors)

    def test_end_date_before_start_date_is_rejected(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                start_date="2026-12-10",
                end_date="2026-12-01",
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("end_date", serializer.errors)

    def test_once_schedule_requires_run_at(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.ONCE,
                local_time=None,
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("run_at", serializer.errors)

    def test_once_schedule_rejects_past_run_at(self):
        past_time = (
            timezone.now() - timedelta(hours=1)
        ).isoformat()

        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.ONCE,
                run_at=past_time,
                local_time=None,
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("run_at", serializer.errors)

    def test_recurring_schedule_requires_local_time(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(local_time=None)
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("local_time", serializer.errors)

    def test_weekly_schedule_requires_weekdays(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.WEEKLY,
                weekdays=[],
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("weekdays", serializer.errors)

    def test_weekly_schedule_rejects_invalid_weekday(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.WEEKLY,
                weekdays=[7],
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("weekdays", serializer.errors)

    def test_weekly_schedule_rejects_duplicate_weekdays(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.WEEKLY,
                weekdays=[0, 0, 2],
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("weekdays", serializer.errors)

    def test_monthly_schedule_requires_valid_day(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.MONTHLY,
                day_of_month=32,
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("day_of_month", serializer.errors)

    def test_valid_monthly_schedule(self):
        serializer = WorkflowScheduleSerializer(
            data=self.valid_daily_data(
                frequency=WorkflowSchedule.Frequency.MONTHLY,
                day_of_month=15,
            )
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_partial_update_uses_existing_schedule_values(self):
        schedule = self.create_daily_schedule()

        serializer = WorkflowScheduleSerializer(
            instance=schedule,
            data={"name": "Updated Schedule"},
            partial=True,
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        updated = serializer.save()

        self.assertEqual(updated.name, "Updated Schedule")
        self.assertEqual(
            updated.frequency,
            WorkflowSchedule.Frequency.DAILY,
        )
        self.assertEqual(updated.local_time, time(9, 30))

    def test_partial_update_rejects_invalid_timezone(self):
        schedule = self.create_daily_schedule()

        serializer = WorkflowScheduleSerializer(
            instance=schedule,
            data={"timezone": "Invalid/Timezone"},
            partial=True,
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("timezone", serializer.errors)
