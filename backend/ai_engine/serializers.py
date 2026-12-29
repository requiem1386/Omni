
from rest_framework import serializers

from ai_engine.models import Conversation, Message


class MessageSerializer(serializers.ModelSerializer):

    class Meta:
        model = Message
        fields = [
            "id",
            "role",
            "content",
            "provider",
            "model_name",
            "input_tokens",
            "output_tokens",
            "latency_ms",
            "created_at",
        ]
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer):

    messages_count = serializers.IntegerField(
        source="messages.count",
        read_only=True,
    )

    class Meta:
        model = Conversation
        fields = [
            "id",
            "title",
            "is_active",
            "messages_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ConversationCreateSerializer(serializers.ModelSerializer):

    class Meta:
        model = Conversation
        fields = ["id", "title"]
        read_only_fields = ["id"]

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Conversation title cannot be empty."
            )

        return value[:200]


class ChatRequestSerializer(serializers.Serializer):

    content = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=20000,
    )

    provider = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=50,
    )

