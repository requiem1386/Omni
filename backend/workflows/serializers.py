
from rest_framework import serializers
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone

from workflows.models import (
    WorkflowSchedule,
    WorkflowScheduleExecution,
)
from django.utils import timezone
from workflows.models import (
    Workflow,
    WorkflowStep,
    WorkflowRun,
    WorkflowStepRun,
    WorkflowExecutionLog,
    WorkflowSchedule,
    WorkflowScheduleExecution,
)


class WorkflowStepSerializer(serializers.ModelSerializer):
    depends_on = serializers.SerializerMethodField()
    depends_on_ids = serializers.ListField(
        child=serializers.UUIDField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = WorkflowStep
        fields = [
            "id",
            "name",
            "description",
            "agent_type",
            "action",
            "instruction",
            "input_data",
            "depends_on",
            "depends_on_ids",
            "order",
            "status",
            "requires_confirmation",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def get_depends_on(self, obj):
        return [
            str(step.pk)
            for step in obj.depends_on.all()
        ]

    def validate_input_data(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Step input_data must be a JSON object."
            )
        return value

    def validate(self, attrs):
        workflow = self.context.get("workflow")

        dependency_ids = attrs.get("depends_on_ids")

        if dependency_ids is None:
            return attrs

        if workflow is None:
            raise serializers.ValidationError(
                "Workflow context is required."
            )

        if len(dependency_ids) != len(set(dependency_ids)):
            raise serializers.ValidationError(
                {"depends_on_ids": "Duplicate dependencies are not allowed."}
            )

        instance_id = (
            self.instance.pk
            if self.instance is not None
            else None
        )

        if instance_id and instance_id in dependency_ids:
            raise serializers.ValidationError(
                {"depends_on_ids": "A step cannot depend on itself."}
            )

        dependencies = list(
            WorkflowStep.objects.filter(
                workflow=workflow,
                pk__in=dependency_ids,
            )
        )

        if len(dependencies) != len(dependency_ids):
            raise serializers.ValidationError(
                {
                    "depends_on_ids": (
                        "Every dependency must belong to this workflow."
                    )
                }
            )

        attrs["_validated_dependencies"] = dependencies
        return attrs

    def create(self, validated_data):
        dependencies = validated_data.pop(
            "_validated_dependencies",
            [],
        )
        validated_data.pop("depends_on_ids", None)

        step = WorkflowStep.objects.create(**validated_data)
        step.depends_on.set(dependencies)
        return step

    def update(self, instance, validated_data):
        dependencies = validated_data.pop(
            "_validated_dependencies",
            None,
        )
        validated_data.pop("depends_on_ids", None)

        for field, value in validated_data.items():
            setattr(instance, field, value)

        instance.save()

        if dependencies is not None:
            instance.depends_on.set(dependencies)

        return instance


class WorkflowSerializer(serializers.ModelSerializer):
    steps = WorkflowStepSerializer(many=True, read_only=True)
    step_count = serializers.SerializerMethodField()

    class Meta:
        model = Workflow
        fields = [
            "id",
            "title",
            "description",
            "goal",
            "status",
            "priority",
            "configuration",
            "scheduled_at",
            "steps",
            "step_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "steps",
            "step_count",
            "created_at",
            "updated_at",
        ]

    def get_step_count(self, obj):
        return obj.steps.count()

    def validate_configuration(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Configuration must be a JSON object."
            )
        return value

    def validate(self, attrs):
        title = attrs.get(
            "title",
            getattr(self.instance, "title", ""),
        )
        goal = attrs.get(
            "goal",
            getattr(self.instance, "goal", ""),
        )

        if not title.strip():
            raise serializers.ValidationError(
                {"title": "Workflow title cannot be empty."}
            )

        if not goal.strip():
            raise serializers.ValidationError(
                {"goal": "Workflow goal cannot be empty."}
            )

        return attrs


class WorkflowRunCreateSerializer(serializers.Serializer):
    context = serializers.DictField(
        required=False,
        default=dict,
    )

    def validate_context(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Execution context must be a JSON object."
            )
        return value


class WorkflowRunSerializer(serializers.ModelSerializer):
    workflow_title = serializers.CharField(
        source="workflow.title",
        read_only=True,
    )
    step_count = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowRun
        fields = [
            "id",
            "workflow",
            "workflow_title",
            "status",
            "context",
            "result",
            "error_message",
            "started_at",
            "completed_at",
            "step_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_step_count(self, obj):
        return obj.step_runs.count()


class WorkflowStepRunSerializer(serializers.ModelSerializer):
    step_name = serializers.CharField(
        source="step.name",
        read_only=True,
    )
    step_order = serializers.IntegerField(
        source="step.order",
        read_only=True,
    )

    class Meta:
        model = WorkflowStepRun
        fields = [
            "id",
            "step",
            "step_name",
            "step_order",
            "status",
            "input_snapshot",
            "result",
            "error_message",
            "attempt_count",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WorkflowExecutionLogSerializer(serializers.ModelSerializer):
    step_name = serializers.CharField(
        source="step.name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = WorkflowExecutionLog
        fields = [
            "id",
            "step",
            "step_name",
            "level",
            "event",
            "message",
            "metadata",
            "created_at",
        ]
        read_only_fields = fields




class WorkflowScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkflowSchedule
        fields = [
            "id",
            "workflow",
            "name",
            "frequency",
            "timezone",
            "run_at",
            "local_time",
            "start_date",
            "end_date",
            "weekdays",
            "day_of_month",
            "context",
            "next_run_at",
            "last_run_at",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "workflow",
            "next_run_at",
            "last_run_at",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def validate_context(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Schedule context must be a JSON object."
            )
        return value

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            raise serializers.ValidationError(
                "Invalid IANA timezone."
            )
        return value

    def validate(self, attrs):
        instance = self.instance

        def get_value(field, default=None):
            if field in attrs:
                return attrs[field]

            if instance is not None:
                return getattr(instance, field)

            return default

        frequency = get_value("frequency")
        run_at = get_value("run_at")
        local_time = get_value("local_time")
        start_date = get_value("start_date")
        end_date = get_value("end_date")
        weekdays = get_value("weekdays", [])
        day_of_month = get_value("day_of_month")
        timezone_name = get_value("timezone", "UTC")

        if end_date and start_date and end_date < start_date:
            raise serializers.ValidationError({
                "end_date": "End date cannot be before start date."
            })

        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            raise serializers.ValidationError({
                "timezone": "Invalid IANA timezone."
            })

        if frequency == WorkflowSchedule.Frequency.ONCE:
            if run_at is None:
                raise serializers.ValidationError({
                    "run_at": "One-time schedules require run_at."
                })

            if not timezone.is_aware(run_at):
                raise serializers.ValidationError({
                    "run_at": "run_at must include timezone information."
                })

            if run_at <= timezone.now():
                raise serializers.ValidationError({
                    "run_at": "run_at must be in the future."
                })

        elif frequency in {
            WorkflowSchedule.Frequency.DAILY,
            WorkflowSchedule.Frequency.WEEKLY,
            WorkflowSchedule.Frequency.MONTHLY,
        }:
            if local_time is None:
                raise serializers.ValidationError({
                    "local_time": "Recurring schedules require local_time."
                })

            if frequency == WorkflowSchedule.Frequency.WEEKLY:
                if (
                    not isinstance(weekdays, list)
                    or not weekdays
                    or any(
                        type(day) is not int or day < 0 or day > 6
                        for day in weekdays
                    )
                ):
                    raise serializers.ValidationError({
                        "weekdays": (
                            "Weekly schedules require a non-empty list "
                            "of weekday numbers from 0 to 6."
                        )
                    })

                if len(weekdays) != len(set(weekdays)):
                    raise serializers.ValidationError({
                        "weekdays": "Duplicate weekdays are not allowed."
                    })

            if frequency == WorkflowSchedule.Frequency.MONTHLY:
                if (
                    type(day_of_month) is not int
                    or not 1 <= day_of_month <= 31
                ):
                    raise serializers.ValidationError({
                        "day_of_month": (
                            "Monthly schedules require a day "
                            "between 1 and 31."
                        )
                    })

        else:
            raise serializers.ValidationError({
                "frequency": "Unsupported schedule frequency."
            })

        return attrs


class WorkflowScheduleExecutionSerializer(serializers.ModelSerializer):
    workflow_run_status = serializers.CharField(
        source="workflow_run.status",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = WorkflowScheduleExecution
        fields = [
            "id",
            "schedule",
            "scheduled_for",
            "workflow_run",
            "workflow_run_status",
            "status",
            "error_message",
            "created_at",
            "dispatched_at",
        ]
        read_only_fields = fields
