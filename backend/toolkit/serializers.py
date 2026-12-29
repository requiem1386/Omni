
from rest_framework import serializers

from toolkit.models import (
    Tool,
    ToolPermission,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)


class ToolSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tool
        fields = [
            "id",
            "name",
            "display_name",
            "description",
            "category",
            "risk_level",
            "requires_confirmation",
        ]
        read_only_fields = fields


class ToolPermissionSerializer(serializers.ModelSerializer):
    tool_name = serializers.CharField(
        source="tool.name",
        read_only=True,
    )
    tool_display_name = serializers.CharField(
        source="tool.display_name",
        read_only=True,
    )

    class Meta:
        model = ToolPermission
        fields = [
            "id",
            "tool",
            "tool_name",
            "tool_display_name",
            "permission",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ToolExecutionRequestSerializer(serializers.Serializer):
    tool_name = serializers.CharField(
        max_length=100,
        trim_whitespace=True,
    )

    input_data = serializers.JSONField(
        required=False,
        default=dict,
    )

    confirmation_token = serializers.CharField(
        required=False,
        allow_blank=False,
        write_only=True,
        trim_whitespace=True,
    )

    def validate_tool_name(self, value):
        if not value:
            raise serializers.ValidationError(
                "Tool name cannot be empty."
            )

        return value

    def validate_input_data(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Input data must be a JSON object."
            )

        if len(value) > 100:
            raise serializers.ValidationError(
                "Input data cannot contain more than 100 fields."
            )

        return value


class ConfirmationDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=["approve", "reject"],
    )


class ToolConfirmationSerializer(serializers.ModelSerializer):
    tool_name = serializers.CharField(
        source="tool.name",
        read_only=True,
    )
    tool_display_name = serializers.CharField(
        source="tool.display_name",
        read_only=True,
    )

    class Meta:
        model = ToolExecutionConfirmation
        fields = [
            "id",
            "tool_name",
            "tool_display_name",
            "status",
            "expires_at",
            "decided_at",
            "consumed_at",
            "created_at",
        ]
        read_only_fields = fields


class ToolExecutionHistorySerializer(serializers.ModelSerializer):
    tool_name = serializers.CharField(
        source="tool.name",
        read_only=True,
        allow_null=True,
    )

    tool_display_name = serializers.CharField(
        source="tool.display_name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = ToolExecutionLog
        fields = [
            "id",
            "tool_name",
            "tool_display_name",
            "status",
            "error_message",
            "execution_time_ms",
            "created_at",
        ]
        read_only_fields = fields


class ToolPermissionSettingsSerializer(serializers.ModelSerializer):
    permission = serializers.SerializerMethodField()

    class Meta:
        model = Tool
        fields = [
            "id",
            "name",
            "display_name",
            "description",
            "category",
            "risk_level",
            "requires_confirmation",
            "permission",
        ]

    def get_permission(self, obj):
        user = self.context["request"].user

        permission = ToolPermission.objects.filter(
            user=user,
            tool=obj,
        ).only("permission").first()

        return (
            permission.permission
            if permission
            else ToolPermission.PermissionLevel.DENIED
        )


class ToolPermissionUpdateSerializer(serializers.Serializer):
    permission = serializers.ChoiceField(
        choices=ToolPermission.PermissionLevel.choices,
        required=True,
    )