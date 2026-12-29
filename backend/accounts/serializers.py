
from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.password_validation import validate_password 
from rest_framework_simplejwt.token_blacklist.models import (
        OutstandingToken,
        BlacklistedToken,
    )
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from .models import DeviceSession
User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={"input_type": "password"}
    )

    password_confirm = serializers.CharField(
        write_only=True,
        style={"input_type": "password"}
    )

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "display_name",
            "password",
            "password_confirm",
        )
        read_only_fields = ("id",)

    def validate_email(self, value):
        value = value.lower().strip()

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "An account with this email already exists."
            )

        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({
                "password_confirm": "Passwords do not match."
            })

        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        password = validated_data.pop("password")

        return User.objects.create_user(
            password=password,
            **validated_data
        )



class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "display_name",
            "first_name",
            "last_name",
            "date_joined",
            "created_at",
        )
        read_only_fields = fields





class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def validate_refresh(self, value):
        try:
            RefreshToken(value)
        except Exception:
            raise serializers.ValidationError(
                "Invalid or expired refresh token."
            )
        return value

    def save(self, **kwargs):
        token = RefreshToken(self.validated_data["refresh"])
        token.blacklist()


class UpdateProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "email",
            "display_name",
            "first_name",
            "last_name",
        )

    def validate_email(self, value):
        value = value.lower().strip()

        queryset = User.objects.filter(email__iexact=value)

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "This email is already registered."
            )

        return value





class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        write_only=True,
        required=True
    )

    new_password = serializers.CharField(
        write_only=True,
        required=True
    )

    confirm_password = serializers.CharField(
        write_only=True,
        required=True
    )

    def validate_old_password(self, value):
        user = self.context["request"].user

        if not user.check_password(value):
            raise serializers.ValidationError(
                "Current password is incorrect."
            )

        return value

    def validate_new_password(self, value):
        user = self.context["request"].user
        validate_password(value, user)
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({
                "confirm_password": "Passwords do not match."
            })

        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError({
                "new_password": "New password must be different."
            })

        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user

        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])

        outstanding_tokens = OutstandingToken.objects.filter(
            user=user
        )

        for token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(
                token=token
            )

        return user

class DeviceSessionSerializer(serializers.ModelSerializer):
    is_current_device = serializers.SerializerMethodField()

    def get_is_current_device(self, obj):
        current_session_id = self.context.get("current_session_id")
        return str(obj.session_id) == str(current_session_id)

    class Meta:
        from .models import DeviceSession

        model = DeviceSession
        fields = (
            "session_id",
            "device_name",
            "device_type",
            "browser",
            "ip_address",
            "is_active",
            "is_current_device",
            "created_at",
            "last_activity",
        )
        read_only_fields = fields


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):

    def validate(self, attrs):
        data = super().validate(attrs)

        request = self.context["request"]
        user_agent = request.META.get("HTTP_USER_AGENT", "")

        ip_address = request.META.get("REMOTE_ADDR")

        # Detect operating system
        device_type = "Unknown"

        if "Windows" in user_agent:
            device_type = "Windows"
        elif "Android" in user_agent:
            device_type = "Android"
        elif "iPhone" in user_agent or "iPad" in user_agent:
            device_type = "iOS"
        elif "Macintosh" in user_agent or "Mac OS X" in user_agent:
            device_type = "macOS"
        elif "Linux" in user_agent:
            device_type = "Linux"

        # Detect browser
        browser = "Unknown"

        if "Edg/" in user_agent:
            browser = "Microsoft Edge"
        elif "OPR/" in user_agent:
            browser = "Opera"
        elif "Firefox/" in user_agent:
            browser = "Mozilla Firefox"
        elif "Chrome/" in user_agent and "Chromium" not in user_agent:
            browser = "Google Chrome"
        elif "Safari/" in user_agent and "Chrome/" not in user_agent:
            browser = "Safari"

        # Create device session
        session = DeviceSession.objects.create(
            user=self.user,
            device_name=device_type,
            device_type=device_type,
            browser=browser,
            ip_address=ip_address,
        )

        refresh = self.get_token(self.user)
        refresh["device_session_id"] = str(session.session_id)

        data["refresh"] = str(refresh)
        data["access"] = str(refresh.access_token)

        return data
