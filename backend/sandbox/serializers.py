from rest_framework import serializers

from sandbox.models import SandboxJob


class SandboxJobCreateSerializer(serializers.Serializer):
    project_id = serializers.UUIDField()
    instruction = serializers.CharField(max_length=20000)
    mode = serializers.ChoiceField(
        choices=SandboxJob.Mode.choices,
        default=SandboxJob.Mode.GUIDED,
    )
    task_id = serializers.UUIDField(required=False, allow_null=True)
    configuration = serializers.JSONField(required=False, default=dict)

    timeout_seconds = serializers.IntegerField(
        required=False,
        default=300,
        min_value=1,
        max_value=1800,
    )
    memory_limit_mb = serializers.IntegerField(
        required=False,
        default=512,
        min_value=64,
        max_value=4096,
    )
    cpu_limit = serializers.FloatField(
        required=False,
        default=1.0,
        min_value=0.1,
        max_value=4.0,
    )
    pids_limit = serializers.IntegerField(
        required=False,
        default=64,
        min_value=16,
        max_value=256,
    )

    def validate_configuration(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Configuration must be a JSON object."
            )

        if "execution_spec" in value:
            raise serializers.ValidationError(
                "Execution specification cannot be supplied by API clients."
            )

        return value


class SandboxJobReadSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    task_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = SandboxJob
        fields = [
            "id",
            "project_id",
            "task_id",
            "mode",
            "status",
            "instruction",
            "configuration",
            "result",
            "error_code",
            "error_message",
            "timeout_seconds",
            "memory_limit_mb",
            "cpu_limit",
            "pids_limit",
            "queued_at",
            "started_at",
            "finished_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields



from sandbox.models import TerminalSession


class TerminalSessionCreateSerializer(serializers.Serializer):
    project_id = serializers.UUIDField()


class TerminalSessionReadSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = TerminalSession
        fields = [
            "id",
            "project_id",
            "status",
            "image",
            "memory_limit_mb",
            "cpu_limit",
            "pids_limit",
            "timeout_seconds",
            "started_at",
            "last_activity",
            "expires_at",
            "closed_at",
            "exit_code",
            "error_code",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
