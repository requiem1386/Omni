
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Task
from .serializers import (
    TaskSerializer,
    TaskStatusUpdateSerializer,
    TaskResultSerializer,
)
from .pagination import TaskPagination
from .permissions import IsAgentService
from .tasks import (
    dispatch_task,
    resume_task_after_confirmation,
)

from toolkit.models import ToolExecutionConfirmation
from toolkit.services.execution_engine import (
    ToolExecutionEngine,
    ToolExecutionError,
    ConfirmationTokenError,
)
from toolkit.services.permission_engine import PermissionDenied
from toolkit.services.registry_instance import tool_registry


logger = logging.getLogger(__name__)


class TaskListCreateView(generics.ListCreateAPIView):
    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = TaskPagination

    def get_queryset(self):
        queryset = Task.objects.filter(user=self.request.user)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        agent_filter = self.request.query_params.get("agent_type")
        if agent_filter:
            queryset = queryset.filter(agent_type=agent_filter)

        priority_filter = self.request.query_params.get("priority")
        if priority_filter:
            queryset = queryset.filter(priority=priority_filter)

        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
            )

        return queryset.order_by("-created_at")

    def perform_create(self, serializer):
        task = serializer.save(user=self.request.user)

        transaction.on_commit(
            lambda: dispatch_task.delay(str(task.id))
        )


class TaskDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TaskSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "id"

    def get_queryset(self):
        return Task.objects.filter(user=self.request.user)


class TaskStatusUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(
                    id=id,
                    user=request.user,
                )
            except Task.DoesNotExist:
                return Response(
                    {"detail": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            serializer = TaskStatusUpdateSerializer(
                data=request.data,
                context={"task": task},
            )

            serializer.is_valid(raise_exception=True)

            new_status = serializer.validated_data["status"]

            if new_status != Task.Status.CANCELLED:
                return Response(
                    {
                        "detail": (
                            "Users can only cancel tasks. "
                            "Other status changes are managed by OMNI AI."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            if task.status == Task.Status.RUNNING:
                return Response(
                    {
                        "detail": (
                            "This task is currently running. "
                            "Safe worker cancellation is not available yet."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            now = timezone.now()

            task.status = Task.Status.CANCELLED
            task.completed_at = now

            task.save(
                update_fields=[
                    "status",
                    "completed_at",
                    "updated_at",
                ]
            )

        return Response(
            TaskSerializer(task).data,
            status=status.HTTP_200_OK,
        )



class TaskConfirmationDecisionView(APIView):
    """
    Approve or reject a Toolkit operation associated with a Task.

    A confirmation can schedule task resumption only once.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, id, confirmation_id):
        decision = request.data.get("decision")

        if decision not in ("approve", "reject"):
            return Response(
                {
                    "detail": (
                        "Decision must be either 'approve' or 'reject'."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        engine = ToolExecutionEngine(registry=tool_registry)

        with transaction.atomic():
            try:
                task = (
                    Task.objects
                    .select_for_update()
                    .get(id=id, user=request.user)
                )
            except Task.DoesNotExist:
                return Response(
                    {"detail": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if task.status != Task.Status.AWAITING_CONFIRMATION:
                return Response(
                    {"detail": "Task is not waiting for confirmation."},
                    status=status.HTTP_409_CONFLICT,
                )

            checkpoint = task.execution_checkpoint

            if not isinstance(checkpoint, dict):
                return Response(
                    {"detail": "Task checkpoint is invalid."},
                    status=status.HTTP_409_CONFLICT,
                )

            pending = checkpoint.get("pending_confirmations")

            if not isinstance(pending, list):
                return Response(
                    {"detail": "Task pending confirmations are invalid."},
                    status=status.HTTP_409_CONFLICT,
                )

            confirmation_id_str = str(confirmation_id)

            matching = [
                item
                for item in pending
                if (
                    isinstance(item, dict)
                    and item.get("confirmation_id") == confirmation_id_str
                )
            ]

            if len(matching) != 1:
                return Response(
                    {
                        "detail": (
                            "Confirmation does not belong to this task."
                        )
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            step_id = matching[0].get("step_id")

            if not isinstance(step_id, str) or not step_id:
                return Response(
                    {"detail": "Confirmation step ID is invalid."},
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                confirmation = (
                    ToolExecutionConfirmation.objects
                    .select_for_update()
                    .get(
                        pk=confirmation_id,
                        user=request.user,
                    )
                )
            except (
                ToolExecutionConfirmation.DoesNotExist,
                ValueError,
                TypeError,
            ):
                return Response(
                    {"detail": "Confirmation request was not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            # ---------------------------------------------
            # Approval
            # ---------------------------------------------

            if decision == "approve":

                scheduled = checkpoint.get(
                    "scheduled_confirmations",
                    [],
                )

                if not isinstance(scheduled, list):
                    scheduled = []

                # Prevent duplicate Celery dispatch.
                if confirmation_id_str in scheduled:
                    return Response(
                        {
                            "detail": (
                                "This confirmation has already been "
                                "scheduled for task resumption."
                            ),
                            "confirmation_status": confirmation.status,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                if (
                    confirmation.status
                    == ToolExecutionConfirmation.Status.PENDING
                ):
                    try:
                        decision_result = engine.decide_confirmation(
                            user=request.user,
                            confirmation_id=confirmation.pk,
                            decision="approve",
                        )
                    except (
                        ToolExecutionError,
                        PermissionDenied,
                    ) as exc:
                        logger.warning(
                            "Task confirmation approval failed. "
                            "TaskID=%s ErrorType=%s",
                            task.id,
                            type(exc).__name__,
                        )

                        return Response(
                            {
                                "detail": (
                                    "Confirmation could not be approved."
                                )
                            },
                            status=status.HTTP_409_CONFLICT,
                        )

                elif (
                    confirmation.status
                    == ToolExecutionConfirmation.Status.APPROVED
                ):
                    # Supports approval through the generic Toolkit API.
                    decision_result = {
                        "status": (
                            ToolExecutionConfirmation.Status.APPROVED
                        ),
                        "confirmation_id": confirmation_id_str,
                    }

                else:
                    return Response(
                        {
                            "detail": (
                                "Confirmation is no longer available."
                            ),
                            "confirmation_status": confirmation.status,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                # Persist the scheduling marker before dispatch.
                scheduled.append(confirmation_id_str)

                checkpoint["scheduled_confirmations"] = scheduled
                checkpoint["updated_at"] = timezone.now().isoformat()

                task.execution_checkpoint = checkpoint

                task.save(
                    update_fields=[
                        "execution_checkpoint",
                        "updated_at",
                    ]
                )

                transaction.on_commit(
                    lambda: resume_task_after_confirmation.delay(
                        str(task.id),
                        confirmation_id_str,
                        step_id,
                    )
                )

                logger.info(
                    "Task confirmation approved and scheduled. "
                    "TaskID=%s StepID=%s",
                    task.id,
                    step_id,
                )

                return Response(
                    {
                        "detail": (
                            "Confirmation approved. "
                            "Task resumption has been scheduled."
                        ),
                        "task_id": str(task.id),
                        "confirmation_id": confirmation_id_str,
                        "confirmation_status": decision_result["status"],
                        "step_id": step_id,
                        "task_status": task.status,
                    },
                    status=status.HTTP_202_ACCEPTED,
                )

            # ---------------------------------------------
            # Rejection
            # ---------------------------------------------

            if (
                confirmation.status
                != ToolExecutionConfirmation.Status.PENDING
            ):
                return Response(
                    {
                        "detail": (
                            "Only pending confirmations can be rejected."
                        ),
                        "confirmation_status": confirmation.status,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                engine.decide_confirmation(
                    user=request.user,
                    confirmation_id=confirmation.pk,
                    decision="reject",
                )
            except (
                ToolExecutionError,
                PermissionDenied,
            ) as exc:
                logger.warning(
                    "Task confirmation rejection failed. "
                    "TaskID=%s ErrorType=%s",
                    task.id,
                    type(exc).__name__,
                )

                return Response(
                    {"detail": "Confirmation could not be rejected."},
                    status=status.HTTP_409_CONFLICT,
                )

            reports = checkpoint.get("step_reports", [])

            if not isinstance(reports, list):
                reports = []

            has_completed_step = any(
                isinstance(report, dict)
                and report.get("status") == "completed"
                for report in reports
            )

            final_status = (
                Task.Status.PARTIALLY_COMPLETED
                if has_completed_step
                else Task.Status.FAILED
            )

            checkpoint["pending_confirmations"] = [
                item
                for item in pending
                if (
                    not isinstance(item, dict)
                    or item.get("confirmation_id") != confirmation_id_str
                )
            ]

            checkpoint["updated_at"] = timezone.now().isoformat()

            now = timezone.now()

            task.execution_checkpoint = checkpoint
            task.status = final_status
            task.error_message = (
                "A required operation was rejected by the user."
            )
            task.completed_at = now

            task.save(
                update_fields=[
                    "execution_checkpoint",
                    "status",
                    "error_message",
                    "completed_at",
                    "updated_at",
                ]
            )

            logger.info(
                "Task confirmation rejected. TaskID=%s StepID=%s",
                task.id,
                step_id,
            )

            return Response(
                {
                    "detail": (
                        "Operation rejected. Task execution was stopped."
                    ),
                    "task_id": str(task.id),
                    "confirmation_id": confirmation_id_str,
                    "confirmation_status": (
                        ToolExecutionConfirmation.Status.REJECTED
                    ),
                    "task_status": task.status,
                },
                status=status.HTTP_200_OK,
            )


class AgentTaskResultView(APIView):
    authentication_classes = []
    permission_classes = [IsAgentService]

    def post(self, request, id):
        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(id=id)
            except Task.DoesNotExist:
                return Response(
                    {"detail": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            serializer = TaskResultSerializer(
                data=request.data,
                context={"task": task},
            )

            serializer.is_valid(raise_exception=True)

            result = serializer.validated_data.get("result", "")
            error_message = serializer.validated_data.get(
                "error_message",
                "",
            )

            task.result = result
            task.error_message = error_message

            if error_message:
                task.status = Task.Status.FAILED
            else:
                task.status = Task.Status.COMPLETED

            task.completed_at = timezone.now()

            task.save(
                update_fields=[
                    "result",
                    "error_message",
                    "status",
                    "completed_at",
                    "updated_at",
                ]
            )

        logger.info(
            "Agent result submitted. TaskID=%s Status=%s",
            task.id,
            task.status,
        )

        return Response(
            {
                "detail": "Task result submitted successfully.",
                "task": TaskSerializer(task).data,
            },
            status=status.HTTP_200_OK,
        )
