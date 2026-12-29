
from pathlib import Path

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.http import FileResponse

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.authentication import DeviceSessionJWTAuthentication
from accounts.models import DeviceSession
from sandbox.models import TerminalSession
from sandbox.serializers import TerminalSessionCreateSerializer, TerminalSessionReadSerializer
from sandbox.services.terminal_session_service import TerminalSessionService, TerminalSessionError
from sandbox.services.websocket_ticket_service import WebSocketTicketService, WebSocketTicketError
from rest_framework.exceptions import ValidationError as DRFValidationError

from sandbox.models import SandboxJob
from sandbox.serializers import (
    SandboxJobCreateSerializer,
    SandboxJobReadSerializer,
)
from sandbox.services.job_service import SandboxJobService


class SandboxJobListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            SandboxJob.objects
            .select_related("project", "task", "created_by")
            .filter(
                created_by=self.request.user,
                project__workspace__user=self.request.user,
            )
            .order_by("-created_at")
        )

    def get(self, request):
        jobs = self.get_queryset()

        serializer = SandboxJobReadSerializer(
            jobs,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data)

    def post(self, request):
        serializer = SandboxJobCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            job = SandboxJobService.create_job(
                user=request.user,
                **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                getattr(exc, "messages", [str(exc)])
            )

        return Response(
            SandboxJobReadSerializer(job).data,
            status=status.HTTP_201_CREATED,
        )


class SandboxJobDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, job_id):
        job = SandboxJobService.get_job(
            user=request.user,
            job_id=job_id,
        )

        if job is None:
            return Response(
                {"detail": "Sandbox job not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(SandboxJobReadSerializer(job).data)


class SandboxJobCancelAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, job_id):
        try:
            job = SandboxJobService.transition(
                job_id=job_id,
                user=request.user,
                new_status=SandboxJob.Status.CANCELLED,
            )
        except DjangoValidationError as exc:
            messages = getattr(exc, "messages", [str(exc)])
            message = " ".join(str(item) for item in messages)

            if "not found" in message.lower():
                return Response(
                    {"detail": "Sandbox job not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            raise DRFValidationError(messages)

        return Response(SandboxJobReadSerializer(job).data)


class SandboxArtifactDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    ARTIFACT_TYPES = {
        "source_zip": {
            "extensions": {".zip"},
            "content_type": "application/zip",
        },
        "windows_exe": {
            "extensions": {".exe"},
            "content_type": "application/octet-stream",
        },
        "windows_installer": {
            "extensions": {".exe"},
            "content_type": "application/octet-stream",
        },
    }

    MAX_ARTIFACT_SIZE = 500 * 1024 * 1024

    def get(self, request, job_id, artifact_type=None):
        job = (
            SandboxJob.objects
            .select_related("project", "created_by")
            .filter(
                Q(created_by=request.user)
                & Q(project__workspace__user=request.user),
                pk=job_id,
                status__in=[
                    SandboxJob.Status.SUCCEEDED,
                    SandboxJob.Status.FAILED,
                    SandboxJob.Status.TIMED_OUT,
                ],
            )
            .first()
        )

        if job is None:
            return self.not_found()

        result = job.result if isinstance(job.result, dict) else {}

        if artifact_type is None:
            artifact = result.get("artifact")
            artifact_type = "source_zip"
        else:
            if artifact_type not in self.ARTIFACT_TYPES:
                return self.not_found()

            artifacts = result.get("artifacts")
            artifact = (
                artifacts.get(artifact_type)
                if isinstance(artifacts, dict)
                else None
            )

        if not isinstance(artifact, dict):
            return self.not_found()

        artifact_name = artifact.get("name")
        artifact_policy = self.ARTIFACT_TYPES[artifact_type]

        if (
            not isinstance(artifact_name, str)
            or not artifact_name
            or len(artifact_name) > 255
            or Path(artifact_name).name != artifact_name
            or Path(artifact_name).suffix.lower()
            not in artifact_policy["extensions"]
        ):
            return self.not_found()

        from django.conf import settings

        artifact_root = (
            Path(settings.BASE_DIR)
            / "media"
            / "sandbox-artifacts"
        ).resolve()

        artifact_path = (artifact_root / artifact_name).resolve()

        try:
            if (
                artifact_path.parent != artifact_root
                or not artifact_path.is_file()
            ):
                return self.not_found()

            file_size = artifact_path.stat().st_size

            if file_size <= 0 or file_size > self.MAX_ARTIFACT_SIZE:
                return self.not_found()

            response = FileResponse(
                artifact_path.open("rb"),
                as_attachment=True,
                filename=artifact_name,
                content_type=artifact_policy["content_type"],
            )
        except (OSError, ValueError):
            return self.not_found()

        response["X-Content-Type-Options"] = "nosniff"
        return response

    @staticmethod
    def not_found():
        return Response(
            {"detail": "Sandbox artifact not found."},
            status=status.HTTP_404_NOT_FOUND,
        )


class TerminalSessionListCreateAPIView(APIView):
    authentication_classes = [DeviceSessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            TerminalSession.objects
            .filter(
                created_by=self.request.user,
                project__workspace__user=self.request.user,
            )
            .order_by("-created_at")
        )

    def get(self, request):
        sessions = self.get_queryset()[:50]

        serializer = TerminalSessionReadSerializer(
            sessions,
            many=True,
        )

        return Response({
            "count": len(serializer.data),
            "sessions": serializer.data,
        })

    def post(self, request):
        serializer = TerminalSessionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        device_session_id = request.auth.get("device_session_id")

        if not device_session_id:
            return Response(
                {"detail": "Device session is missing."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            device_session = DeviceSession.objects.get(
                session_id=device_session_id,
                user=request.user,
                is_active=True,
            )
        except DeviceSession.DoesNotExist:
            return Response(
                {"detail": "Active device session not found."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            session = TerminalSessionService().create_session(
                user=request.user,
                device_session=device_session,
                project_id=serializer.validated_data["project_id"],
            )
        except TerminalSessionError as exc:
            error = str(exc)

            if error == "PROJECT_NOT_FOUND":
                response_status = status.HTTP_404_NOT_FOUND
            elif error == "INVALID_PROJECT_ID":
                response_status = status.HTTP_400_BAD_REQUEST
            elif error == "MAX_ACTIVE_TERMINAL_SESSIONS":
                response_status = status.HTTP_429_TOO_MANY_REQUESTS
            elif error == "USER_ACCOUNT_INACTIVE":
                response_status = status.HTTP_403_FORBIDDEN
            elif error in {
                "AUTHENTICATION_REQUIRED",
                "INVALID_DEVICE_SESSION",
            }:
                response_status = status.HTTP_401_UNAUTHORIZED
            else:
                response_status = status.HTTP_503_SERVICE_UNAVAILABLE

            return Response(
                {"detail": error},
                status=response_status,
            )

        return Response(
            TerminalSessionReadSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


class TerminalSessionStopAPIView(APIView):
    authentication_classes = [DeviceSessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):
        try:
            session = TerminalSessionService().stop_session(
                user=request.user,
                session_id=session_id,
            )
        except TerminalSessionError as exc:
            error = str(exc)

            response_status = (
                status.HTTP_404_NOT_FOUND
                if error == "TERMINAL_SESSION_NOT_FOUND"
                else status.HTTP_400_BAD_REQUEST
            )

            return Response(
                {"detail": error},
                status=response_status,
            )

        return Response(TerminalSessionReadSerializer(session).data)


class TerminalSessionTicketAPIView(APIView):
    authentication_classes = [DeviceSessionJWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):
        try:
            result = WebSocketTicketService().issue_ticket(
                user=request.user,
                session_id=session_id,
            )
        except WebSocketTicketError as exc:
            error = str(exc)

            if error == "TERMINAL_SESSION_NOT_FOUND":
                response_status = status.HTTP_404_NOT_FOUND
            elif error in {
                "TERMINAL_SESSION_NOT_RUNNING",
                "TERMINAL_SESSION_EXPIRED",
            }:
                response_status = status.HTTP_409_CONFLICT
            elif error in {
                "AUTHENTICATION_REQUIRED",
                "INVALID_DEVICE_SESSION",
            }:
                response_status = status.HTTP_401_UNAUTHORIZED
            elif error == "USER_ACCOUNT_INACTIVE":
                response_status = status.HTTP_403_FORBIDDEN
            else:
                response_status = status.HTTP_400_BAD_REQUEST

            return Response(
                {"detail": error},
                status=response_status,
            )

        # The raw ticket is returned only once. Never log this response.
        return Response({
            "ticket": result["token"],
            "expires_at": result["expires_at"],
            "expires_in": WebSocketTicketService.TTL_SECONDS,
            "subprotocol": "omniai.terminal.v1",
        })

