from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers


User = get_user_model()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetVerifySerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.RegexField(
        regex=r"^[0-9]{6}$",
        error_messages={
            "invalid": "Enter a valid 6-digit verification code."
        }
    )

    def validate_email(self, value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    reset_token = serializers.CharField(
        write_only=True,
        trim_whitespace=True
    )
    new_password = serializers.CharField(
        write_only=True,
        min_length=8
    )
    new_password_confirm = serializers.CharField(
        write_only=True,
        min_length=8
    )

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({
                "new_password_confirm": "Passwords do not match."
            })

        validate_password(attrs["new_password"])

        return attrs
