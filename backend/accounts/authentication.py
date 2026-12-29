from django.utils import timezone

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import DeviceSession


class DeviceSessionJWTAuthentication(JWTAuthentication):

    def authenticate(self, request):
        result = super().authenticate(request)

        if result is None:
            return None

        user, validated_token = result

        session_id = validated_token.get("device_session_id")

        if not session_id:
            raise AuthenticationFailed(
                "Device session is missing. Please login again."
            )

        try:
            active_session = DeviceSession.objects.get(
                session_id=session_id,
                user=user,
                is_active=True
            )
        except DeviceSession.DoesNotExist:
            raise AuthenticationFailed(
                "This device session has been revoked. Please login again."
            )

        active_session.last_activity = timezone.now()
        active_session.save(update_fields=["last_activity"])

        return user, validated_token
