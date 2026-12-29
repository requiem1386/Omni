import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework_simplejwt.token_blacklist.models import (
    OutstandingToken,
    BlacklistedToken,
)

from .models import DeviceSession, PasswordResetOTP
from .password_reset_serializers import (
    PasswordResetRequestSerializer,
    PasswordResetVerifySerializer,
    PasswordResetConfirmSerializer,
)
from .services.password_reset import PasswordResetOTPService


logger = logging.getLogger(__name__)
User = get_user_model()


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]

        user = User.objects.filter(
            email__iexact=email
        ).first()

        if user:
            try:
                PasswordResetOTPService.request_otp(user)
            except Exception:
                logger.exception(
                    "Password reset email could not be sent."
                )

        return Response(
            {
                "detail": (
                    "If an account exists with this email, "
                    "a verification code will be sent."
                )
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetVerifyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PasswordResetVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]
        code = serializer.validated_data["code"]

        user = User.objects.filter(
            email__iexact=email
        ).first()

        if not user:
            return Response(
                {"detail": "Invalid or expired verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp = PasswordResetOTPService.verify_otp(user, code)

        if not otp:
            return Response(
                {"detail": "Invalid or expired verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reset_token = PasswordResetOTPService.issue_reset_token(otp)

        return Response(
            {
                "detail": "Verification successful.",
                "reset_token": reset_token,
                "expires_in": (
                    PasswordResetOTPService.RESET_TOKEN_EXPIRY_MINUTES
                    * 60
                ),
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        reset_token = serializer.validated_data["reset_token"]
        new_password = serializer.validated_data["new_password"]

        otp = PasswordResetOTPService.find_valid_reset_token(
            reset_token
        )

        if not otp:
            return Response(
                {"detail": "Invalid or expired password reset token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            otp = PasswordResetOTP.objects.select_for_update().filter(
                pk=otp.pk,
                reset_token_used=False,
                reset_token_expires_at__gt=timezone.now(),
            ).select_related("user").first()

            if not otp:
                return Response(
                    {
                        "detail": (
                            "Invalid or expired password reset token."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            user = otp.user

            try:
                validate_password(new_password, user)
            except Exception as error:
                from django.core.exceptions import ValidationError

                if isinstance(error, ValidationError):
                    return Response(
                        {"new_password": list(error.messages)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                raise

            user.set_password(new_password)
            user.save(update_fields=["password"])

            otp.reset_token_used = True
            otp.save(update_fields=["reset_token_used"])

            PasswordResetOTP.objects.filter(
                user=user,
                consumed_at__isnull=True,
            ).exclude(pk=otp.pk).update(
                consumed_at=timezone.now()
            )

            DeviceSession.objects.filter(
                user=user,
                is_active=True,
            ).update(is_active=False)

            outstanding_tokens = OutstandingToken.objects.filter(
                user=user
            )

            for token in outstanding_tokens:
                BlacklistedToken.objects.get_or_create(token=token)

        return Response(
            {
                "detail": (
                    "Password has been reset successfully. "
                    "Please log in again."
                )
            },
            status=status.HTTP_200_OK,
        )
