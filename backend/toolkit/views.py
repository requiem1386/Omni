
import logging

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from toolkit.services.bootstrap import initialize_builtin_tools
from toolkit.models import (
    Tool,
    ToolPermission,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)

from toolkit.serializers import (
    ToolSerializer,
    ToolPermissionSerializer,
    ToolExecutionRequestSerializer,
    ConfirmationDecisionSerializer,
    ToolConfirmationSerializer,
    ToolExecutionHistorySerializer,
    ToolPermissionSettingsSerializer,
    ToolPermissionUpdateSerializer,
)

from toolkit.services.execution_engine import (
    ToolExecutionEngine,
    ToolExecutionError,
)

from toolkit.services.permission_engine import PermissionDenied

from toolkit.services.registry_instance import tool_registry


logger = logging.getLogger(__name__)


def get_execution_engine():
    return ToolExecutionEngine(
        registry=tool_registry,
    )


class ToolListAPIView(generics.ListAPIView):
    """
    Returns enabled tools available in the system.
    """

    serializer_class = ToolSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Tool.objects.filter(
            is_enabled=True
        ).order_by("category", "name")


class MyToolPermissionsAPIView(generics.ListAPIView):
    """
    Returns only the authenticated user's explicit tool permissions.
    """

    serializer_class = ToolPermissionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            ToolPermission.objects
            .filter(user=self.request.user)
            .select_related("tool")
            .order_by("tool__category", "tool__name")
        )

class ToolPermissionSettingsAPIView(APIView):
    """
    Returns and updates the authenticated user's tool permissions.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tools = Tool.objects.filter(
            is_enabled=True
        ).order_by("category", "name")

        serializer = ToolPermissionSettingsSerializer(
            tools,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data)

    def patch(self, request, tool_id):
        serializer = ToolPermissionUpdateSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        try:
            tool = Tool.objects.get(
                pk=tool_id,
                is_enabled=True,
            )
        except (Tool.DoesNotExist, ValueError, TypeError):
            return Response(
                {
                    "status": "error",
                    "message": "Tool not found or disabled.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        permission, created = ToolPermission.objects.update_or_create(
            user=request.user,
            tool=tool,
            defaults={
                "permission": serializer.validated_data["permission"],
            },
        )

        return Response(
            {
                "status": "success",
                "tool_id": str(tool.pk),
                "tool_name": tool.name,
                "permission": permission.permission,
                "created": created,
            },
            status=status.HTTP_200_OK,
        )

class ToolExecutionAPIView(APIView):
    """
    Executes a registered tool after permission checks.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ToolExecutionRequestSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        initialize_builtin_tools()

        engine = get_execution_engine()

        try:
            result = engine.execute(
                user=request.user,
                tool_name=data["tool_name"],
                input_data=data["input_data"],
                confirmation_token=data.get(
                    "confirmation_token"
                ),
            )

        except PermissionDenied as exc:
            return Response(
                {
                    "status": "denied",
                    "message": str(exc),
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        except ToolExecutionError as exc:
            return Response(
                {
                    "status": "error",
                    "message": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if result.get("status") == "requires_confirmation":
            return Response(
                result,
                status=status.HTTP_202_ACCEPTED,
            )

        return Response(
            result,
            status=status.HTTP_200_OK,
        )


class ToolConfirmationListAPIView(generics.ListAPIView):
    """
    Returns the authenticated user's pending or approved confirmations.
    """

    serializer_class = ToolConfirmationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            ToolExecutionConfirmation.objects
            .filter(
                user=self.request.user,
                status__in=[
                    ToolExecutionConfirmation.Status.PENDING,
                    ToolExecutionConfirmation.Status.APPROVED,
                ],
            )
            .select_related("tool")
            .order_by("-created_at")
        )



class ToolConfirmationDecisionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, confirmation_id):
        serializer = ConfirmationDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        decision = serializer.validated_data["decision"]
        engine = get_execution_engine()

        try:
            result = engine.decide_confirmation(
                user=request.user,
                confirmation_id=confirmation_id,
                decision=decision,
            )

        except PermissionDenied as exc:
            return Response(
                {"status": "denied", "message": str(exc)},
                status=status.HTTP_403_FORBIDDEN,
            )

        except ToolExecutionError as exc:
            # If this was an expired Gmail send confirmation,
            # return its draft to editable state.
            from gmail_integration.services.confirmation_service import (
                GmailConfirmationService,
            )

            GmailConfirmationService.release_draft(
                request.user,
                confirmation_id,
            )

            return Response(
                {"status": "error", "message": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if decision == "reject":
            from gmail_integration.services.confirmation_service import (
                GmailConfirmationService,
            )

            GmailConfirmationService.release_draft(
                request.user,
                confirmation_id,
            )

        return Response(result, status=status.HTTP_200_OK)


class ToolExecutionHistoryAPIView(generics.ListAPIView):
    """
    Returns execution metadata belonging only to the authenticated user.
    """

    serializer_class = ToolExecutionHistorySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            ToolExecutionLog.objects
            .filter(user=self.request.user)
            .select_related("tool")
            .order_by("-created_at")
        )
