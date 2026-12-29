from rest_framework import serializers

from .models import Task


class TaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = (
            "id",
            "title",
            "description",
            "agent_type",
            "status",
            "priority",
            "result",
            "error_message",
            "scheduled_at",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        )

        read_only_fields = (
            "id",
            "status",
            "result",
            "error_message",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        )

    def validate_scheduled_at(self, value):
        if value is not None:
            from django.utils import timezone

            if value <= timezone.now():
                raise serializers.ValidationError(
                    "Scheduled time must be in the future."
                )

        return value


class TaskStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=Task.Status.choices
    )

    ALLOWED_TRANSITIONS = {
        Task.Status.PENDING: {
            Task.Status.QUEUED,
            Task.Status.RUNNING,
            Task.Status.CANCELLED,
        },
        Task.Status.QUEUED: {
            Task.Status.RUNNING,
            Task.Status.CANCELLED,
            Task.Status.FAILED,
        },
        Task.Status.RUNNING: {
            Task.Status.AWAITING_CONFIRMATION,
            Task.Status.NEEDS_USER_INPUT,
            Task.Status.PARTIALLY_COMPLETED,
            Task.Status.COMPLETED,
            Task.Status.FAILED,
            Task.Status.CANCELLED,
        },
        Task.Status.AWAITING_CONFIRMATION: {
            Task.Status.QUEUED,
            Task.Status.RUNNING,
            Task.Status.FAILED,
            Task.Status.CANCELLED,
        },
        Task.Status.NEEDS_USER_INPUT: {
            Task.Status.QUEUED,
            Task.Status.RUNNING,
            Task.Status.FAILED,
            Task.Status.CANCELLED,
        },
        Task.Status.PARTIALLY_COMPLETED: {
            Task.Status.QUEUED,
            Task.Status.RUNNING,
            Task.Status.COMPLETED,
            Task.Status.FAILED,
            Task.Status.CANCELLED,
        },
        Task.Status.COMPLETED: set(),
        Task.Status.FAILED: set(),
        Task.Status.CANCELLED: set(),
    }

    def validate_status(self, new_status):
        task = self.context["task"]
        current_status = task.status

        allowed = self.ALLOWED_TRANSITIONS.get(
            current_status,
            set(),
        )

        if new_status not in allowed:
            raise serializers.ValidationError(
                f"Cannot change task status from "
                f"'{current_status}' to '{new_status}'."
            )

        return new_status


class TaskResultSerializer(serializers.Serializer):
    result = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50000,
    )

    error_message = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=10000,
    )

    def validate(self, attrs):
        task = self.context["task"]

        if task.status != Task.Status.RUNNING:
            raise serializers.ValidationError(
                "Results can only be submitted for running tasks."
            )

        if not attrs.get("result") and not attrs.get("error_message"):
            raise serializers.ValidationError(
                "Either a result or an error message is required."
            )

        if attrs.get("result") and attrs.get("error_message"):
            raise serializers.ValidationError(
                "A task cannot have both a successful result and an error."
            )

        return attrs