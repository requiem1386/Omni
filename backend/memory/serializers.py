
from rest_framework import serializers

from .models import Memory


class MemorySerializer(serializers.ModelSerializer):

    class Meta:
        model = Memory

        fields = [
            "id",
            "title",
            "content",
            "memory_type",
            "category",
            "source",
            "confidence",
            "importance",
            "is_active",
            "expires_at",
            "last_accessed_at",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "source",
            "last_accessed_at",
            "created_at",
            "updated_at",
        ]

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Memory title cannot be empty."
            )

        if len(value) > 200:
            raise serializers.ValidationError(
                "Memory title cannot exceed 200 characters."
            )

        return value

    def validate_content(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Memory content cannot be empty."
            )

        return value

    def validate_category(self, value):
        value = value.strip()

        if len(value) > 100:
            raise serializers.ValidationError(
                "Category cannot exceed 100 characters."
            )

        return value

    def validate_confidence(self, value):
        if not 0 <= value <= 1:
            raise serializers.ValidationError(
                "Confidence must be between 0 and 1."
            )

        return value

    def validate_importance(self, value):
        if not 1 <= value <= 5:
            raise serializers.ValidationError(
                "Importance must be between 1 and 5."
            )

        return value
