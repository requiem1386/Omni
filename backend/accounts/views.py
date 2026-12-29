from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import (
    OutstandingToken,
    BlacklistedToken,
)

from .models import DeviceSession
from .serializers import (
    RegisterSerializer,
    ProfileSerializer,
    UpdateProfileSerializer,
    LogoutSerializer,
    ChangePasswordSerializer,
    DeviceSessionSerializer,
    CustomTokenObtainPairSerializer,
)


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = ProfileSerializer(request.user)
        return Response(serializer.data)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            {"detail": "Successfully logged out."},
            status=status.HTTP_205_RESET_CONTENT
        )


class UpdateProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        serializer = UpdateProfileSerializer(
            request.user,
            data=request.data,
            partial=True
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({
            "detail": "Profile updated successfully.",
            "user": serializer.data
        })


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request}
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({
            "detail": "Password changed successfully."
        })


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class DeviceSessionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sessions = DeviceSession.objects.filter(
            user=request.user,
            is_active=True
        ).order_by("-last_activity")

        current_session_id = request.auth.get("device_session_id")

        serializer = DeviceSessionSerializer(
            sessions,
            many=True,
            context={
                "current_session_id": current_session_id
            }
        )

        return Response({
            "count": sessions.count(),
            "devices": serializer.data
        })

class CurrentDeviceLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        session_id = request.auth.get("device_session_id")

        if not session_id:
            return Response(
                {"detail": "Device session not found in access token."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            device_session = DeviceSession.objects.get(
                session_id=session_id,
                user=request.user,
                is_active=True
            )
        except DeviceSession.DoesNotExist:
            return Response(
                {"detail": "Active device session not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        outstanding_tokens = OutstandingToken.objects.filter(
            user=request.user
        )

        for outstanding in outstanding_tokens:
            if outstanding.token == str(request.auth):
                continue

            try:
                token = RefreshToken(outstanding.token)
                if token.get("device_session_id") == str(session_id):
                    BlacklistedToken.objects.get_or_create(
                        token=outstanding
                    )
            except Exception:
                continue

        device_session.is_active = False
        device_session.save(update_fields=["is_active"])

        return Response(
            {"detail": "Successfully logged out from this device only."},
            status=status.HTTP_200_OK
        )


class LogoutAllDevicesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user

        # Disable all active device sessions
        DeviceSession.objects.filter(
            user=user,
            is_active=True
        ).update(is_active=False)

        # Blacklist all outstanding refresh tokens
        outstanding_tokens = OutstandingToken.objects.filter(
            user=user
        )

        for token in outstanding_tokens:
            BlacklistedToken.objects.get_or_create(
                token=token
            )

        return Response({
            "detail": "Successfully logged out from all devices.",
            "logged_out_devices": outstanding_tokens.count()
        })
