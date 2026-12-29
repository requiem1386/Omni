import logging

from rest_framework import generics, status
from django.core.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_engine.models import Conversation
from ai_engine.serializers import (
    ConversationSerializer,
    ConversationCreateSerializer,
    MessageSerializer,
    ChatRequestSerializer,
)
from ai_engine.services.conversation_service import ConversationService
from ai_engine.services.chat_service import (
    ChatService,
    ChatServiceError,
)


logger = logging.getLogger(__name__)


class ConversationListCreateView(generics.ListCreateAPIView):

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ConversationService.list_conversations(
            self.request.user
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ConversationCreateSerializer

        return ConversationSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class ConversationDetailView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        result = ConversationService.get_history(
            user=request.user,
            conversation_id=pk,
        )

        if result is None:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response({
            "conversation": ConversationSerializer(
                result["conversation"]
            ).data,
            "messages": MessageSerializer(
                result["messages"],
                many=True,
            ).data,
        })


class ConversationArchiveView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        result = ConversationService.archive_conversation(
            user=request.user,
            conversation_id=pk,
        )

        if not result:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {"detail": "Conversation archived successfully."},
            status=status.HTTP_200_OK,
        )


class ConversationDeleteView(APIView):

    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        result = ConversationService.delete_conversation(
            user=request.user,
            conversation_id=pk,
        )

        if not result:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


class ChatAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        # Validate incoming request.
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        content = serializer.validated_data["content"]
        provider_name = serializer.validated_data.get("provider")

        # Verify conversation ownership and active status.
        conversation = ConversationService.get_conversation(
            user=request.user,
            conversation_id=pk,
        )

        if conversation is None or not conversation.is_active:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Execute ChatService.
        try:
            result = ChatService().send_message(
                user=request.user,
                conversation_id=conversation.id,
                content=content,
                provider_name=provider_name,
            )

        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except ChatServiceError:
            return Response(
                {"detail": "AI service is temporarily unavailable."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        assistant_message = result["assistant_message"]

        return Response(
    {
        "user_message": MessageSerializer(
            result["user_message"]
        ).data,
        "assistant_message": MessageSerializer(
            result["assistant_message"]
        ).data,
        "provider": result["provider"],
        "model": result["model"],
        "latency_ms": result["latency_ms"],
        "memories_used": result["memories_used"],
    },
    status=status.HTTP_200_OK,
)

from dataclasses import asdict

from django.shortcuts import get_object_or_404
from rest_framework import serializers

from projects.models import Project
from ai_engine.software_engineering.engine import SoftwareEngineeringEngine
from ai_engine.software_engineering.schemas import EngineeringMode


class CodePlanningRequestSerializer(serializers.Serializer):
    goal = serializers.CharField(
        max_length=10000,
        allow_blank=False,
        trim_whitespace=True,
    )
    mode = serializers.ChoiceField(
        choices=[(mode.value, mode.value) for mode in EngineeringMode],
        default=EngineeringMode.GUIDED.value,
    )
    constraints = serializers.ListField(
        child=serializers.CharField(max_length=1000),
        required=False,
        default=list,
        max_length=100,
    )
    provider = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=False,
    )
    include_file_contents = serializers.BooleanField(
        required=False,
        default=False,
    )


class CodePlanningAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        serializer = CodePlanningRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = get_object_or_404(
            Project.objects.select_related("workspace"),
            id=project_id,
            workspace__user=request.user,
        )

        data = serializer.validated_data

        result = SoftwareEngineeringEngine().plan(
            project=project,
            goal=data["goal"],
            mode=EngineeringMode(data["mode"]),
            constraints=data["constraints"],
            provider_name=data.get("provider"),
            include_file_contents=data["include_file_contents"],
        )

        response_data = asdict(result)

        if result.status.value == "failed":
            return Response(
                response_data,
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            response_data,
            status=status.HTTP_200_OK,
        )


from rest_framework import serializers
from ai_engine.software_engineering.execution_service import (
    CodingExecutionService,
    CodingExecutionError,
)


class CodingExecutionRequestSerializer(serializers.Serializer):
    goal = serializers.CharField(
        max_length=20000,
        allow_blank=False,
        trim_whitespace=True,
    )
    mode = serializers.ChoiceField(
        choices=["guided", "autonomous"],
        default="autonomous",
    )
    constraints = serializers.ListField(
        child=serializers.CharField(max_length=1000),
        required=False,
        default=list,
        max_length=100,
    )
    provider = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=False,
    )


class CodingExecutionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, project_id):
        serializer = CodingExecutionRequestSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        try:
            result = CodingExecutionService().execute(
                user=request.user,
                project_id=project_id,
                goal=data["goal"],
                mode=data["mode"],
                constraints=data["constraints"],
                provider_name=data.get("provider"),
            )

        except CodingExecutionError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        except ValidationError as exc:
            return Response(
                {"detail": exc.messages},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception:
            logger.exception("Coding Agent execution request failed.")
            return Response(
                {"detail": "Coding Agent could not process the request."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            result,
            status=status.HTTP_202_ACCEPTED,
        )
