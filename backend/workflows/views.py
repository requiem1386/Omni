
import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from toolkit.models import ToolExecutionConfirmation

from toolkit.services.execution_engine import (
    ToolExecutionEngine,
    ToolExecutionError,
)

from toolkit.services.permission_engine import PermissionDenied
from toolkit.services.registry_instance import tool_registry

from workflows.models import (
    Workflow,
    WorkflowStep,
    WorkflowRun,
    WorkflowStepRun,
    WorkflowExecutionLog,
    WorkflowSchedule,
    WorkflowScheduleExecution,
)

from workflows.permissions import IsWorkflowOwner

from workflows.serializers import (
    WorkflowSerializer,
    WorkflowStepSerializer,
    WorkflowRunSerializer,
    WorkflowRunCreateSerializer,
    WorkflowStepRunSerializer,
    WorkflowExecutionLogSerializer,
    WorkflowScheduleSerializer,
    WorkflowScheduleExecutionSerializer,
)

from workflows.services.validation import (
    WorkflowValidator,
    WorkflowValidationError,
)

from workflows.services.scheduling import initialize_schedule

from workflows.tasks import (
    execute_workflow_run,
    resume_workflow_after_confirmation,
)


logger = logging.getLogger(__name__)


NON_TERMINAL_RUN_STATUSES = {
    WorkflowRun.Status.PENDING,
    WorkflowRun.Status.RUNNING,
    WorkflowRun.Status.PAUSED,
    WorkflowRun.Status.AWAITING_CONFIRMATION,
    WorkflowRun.Status.NEEDS_USER_INPUT,
}


def _workflow_has_runs(workflow):
    return workflow.runs.exists()


def _workflow_mutation_error(workflow):
    if _workflow_has_runs(workflow):
        return Response(
            {
                "detail": (
                    "Workflow structure is locked because execution "
                    "history already exists."
                )
            },
            status=status.HTTP_409_CONFLICT,
        )

    if workflow.status not in {
        Workflow.Status.DRAFT,
        Workflow.Status.PAUSED,
    }:
        return Response(
            {
                "detail": (
                    "Workflow can only be modified while draft or paused."
                )
            },
            status=status.HTTP_409_CONFLICT,
        )

    return None


# ============================================================
# WORKFLOW LIST / CREATE
# ============================================================

class WorkflowListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        workflows = (
            Workflow.objects
            .filter(user=request.user)
            .prefetch_related("steps")
        )

        workflow_status = request.query_params.get("status")

        if workflow_status:
            if workflow_status not in Workflow.Status.values:
                return Response(
                    {"detail": "Invalid workflow status."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            workflows = workflows.filter(status=workflow_status)

        serializer = WorkflowSerializer(
            workflows,
            many=True,
        )

        return Response(serializer.data)

    def post(self, request):
        serializer = WorkflowSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        workflow = serializer.save(user=request.user)

        return Response(
            WorkflowSerializer(workflow).data,
            status=status.HTTP_201_CREATED,
        )


# ============================================================
# WORKFLOW DETAIL
# ============================================================

class WorkflowDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, workflow_id):
        try:
            return Workflow.objects.get(
                pk=workflow_id,
                user=request.user,
            )
        except Workflow.DoesNotExist:
            return None

    def get(self, request, workflow_id):
        workflow = self.get_object(request, workflow_id)

        if workflow is None:
            return Response(
                {"detail": "Workflow not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            WorkflowSerializer(workflow).data
        )

    def patch(self, request, workflow_id):
        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            error_response = _workflow_mutation_error(workflow)

            if error_response:
                return error_response

            serializer = WorkflowSerializer(
                workflow,
                data=request.data,
                partial=True,
            )

            serializer.is_valid(raise_exception=True)
            workflow = serializer.save()

        return Response(
            WorkflowSerializer(workflow).data
        )

    def delete(self, request, workflow_id):
        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if workflow.runs.exists():
                return Response(
                    {
                        "detail": (
                            "Workflow cannot be deleted because "
                            "execution history exists."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            workflow.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


# ============================================================
# WORKFLOW STATUS
# ============================================================

class WorkflowStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workflow_id):
        action = request.data.get("action")

        allowed_actions = {
            "activate",
            "pause",
            "archive",
        }

        if action not in allowed_actions:
            return Response(
                {
                    "detail": (
                        "Action must be activate, pause or archive."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if workflow.status == Workflow.Status.ARCHIVED:
                return Response(
                    {"detail": "Archived workflows cannot be changed."},
                    status=status.HTTP_409_CONFLICT,
                )

            if action == "activate":
                if workflow.status == Workflow.Status.ACTIVE:
                    return Response(
                        {"detail": "Workflow is already active."},
                        status=status.HTTP_200_OK,
                    )

                try:
                    report = WorkflowValidator.assert_valid(workflow)

                except WorkflowValidationError as exc:
                    return Response(
                        {
                            "detail": "Workflow validation failed.",
                            "errors": getattr(
                                exc,
                                "errors",
                                [str(exc)],
                            ),
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if report["active_steps"] > 20:
                    return Response(
                        {
                            "detail": (
                                "A workflow cannot contain more than "
                                "20 active steps."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                workflow.status = Workflow.Status.ACTIVE

            elif action == "pause":
                if workflow.status != Workflow.Status.ACTIVE:
                    return Response(
                        {
                            "detail": (
                                "Only active workflows can be paused."
                            )
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                workflow.status = Workflow.Status.PAUSED

            elif action == "archive":
                workflow.status = Workflow.Status.ARCHIVED

            workflow.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

        return Response(
            WorkflowSerializer(workflow).data
        )


# ============================================================
# WORKFLOW STEPS
# ============================================================

class WorkflowStepListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get_workflow(self, request, workflow_id):
        try:
            return Workflow.objects.get(
                pk=workflow_id,
                user=request.user,
            )
        except Workflow.DoesNotExist:
            return None

    def get(self, request, workflow_id):
        workflow = self.get_workflow(request, workflow_id)

        if workflow is None:
            return Response(
                {"detail": "Workflow not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        steps = workflow.steps.prefetch_related("depends_on").all()

        return Response(
            WorkflowStepSerializer(steps, many=True).data
        )

    def post(self, request, workflow_id):
        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            error_response = _workflow_mutation_error(workflow)

            if error_response:
                return error_response

            serializer = WorkflowStepSerializer(
                data=request.data,
                context={"workflow": workflow},
            )

            serializer.is_valid(raise_exception=True)
            step = serializer.save(workflow=workflow)

        return Response(
            WorkflowStepSerializer(step).data,
            status=status.HTTP_201_CREATED,
        )


class WorkflowStepDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, workflow_id, step_id):
        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            error_response = _workflow_mutation_error(workflow)

            if error_response:
                return error_response

            step = (
                WorkflowStep.objects
                .filter(
                    pk=step_id,
                    workflow=workflow,
                )
                .first()
            )

            if step is None:
                return Response(
                    {"detail": "Workflow step not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            serializer = WorkflowStepSerializer(
                step,
                data=request.data,
                partial=True,
                context={"workflow": workflow},
            )

            serializer.is_valid(raise_exception=True)
            step = serializer.save()

        return Response(
            WorkflowStepSerializer(step).data
        )

    def delete(self, request, workflow_id, step_id):
        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            error_response = _workflow_mutation_error(workflow)

            if error_response:
                return error_response

            step = (
                WorkflowStep.objects
                .filter(
                    pk=step_id,
                    workflow=workflow,
                )
                .first()
            )

            if step is None:
                return Response(
                    {"detail": "Workflow step not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            step.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


# ============================================================
# WORKFLOW RUNS
# ============================================================

class WorkflowRunListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get_workflow(self, request, workflow_id):
        try:
            return Workflow.objects.get(
                pk=workflow_id,
                user=request.user,
            )
        except Workflow.DoesNotExist:
            return None

    def get(self, request, workflow_id):
        workflow = self.get_workflow(request, workflow_id)

        if workflow is None:
            return Response(
                {"detail": "Workflow not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        runs = (
            WorkflowRun.objects
            .filter(
                workflow=workflow,
                user=request.user,
            )
            .select_related("workflow")
        )

        return Response(
            WorkflowRunSerializer(runs, many=True).data
        )

    def post(self, request, workflow_id):
        serializer = WorkflowRunCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            workflow = (
                Workflow.objects
                .select_for_update()
                .filter(
                    pk=workflow_id,
                    user=request.user,
                )
                .first()
            )

            if workflow is None:
                return Response(
                    {"detail": "Workflow not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if workflow.status != Workflow.Status.ACTIVE:
                return Response(
                    {
                        "detail": (
                            "Only active workflows can be executed."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                WorkflowValidator.assert_valid(workflow)

            except WorkflowValidationError as exc:
                return Response(
                    {
                        "detail": "Workflow validation failed.",
                        "errors": getattr(
                            exc,
                            "errors",
                            [str(exc)],
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            context = serializer.validated_data["context"]

            from workflows.services.execution import (
                WorkflowExecutionService,
            )

            context = WorkflowExecutionService._sanitize(context)

            run = WorkflowRun.objects.create(
                workflow=workflow,
                user=request.user,
                status=WorkflowRun.Status.PENDING,
                context=context,
            )

            transaction.on_commit(
                lambda run_id=str(run.pk):
                execute_workflow_run.delay(run_id)
            )

        return Response(
            WorkflowRunSerializer(run).data,
            status=status.HTTP_202_ACCEPTED,
        )


class WorkflowRunDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, run_id):
        try:
            run = (
                WorkflowRun.objects
                .select_related("workflow")
                .prefetch_related("step_runs")
                .get(
                    pk=run_id,
                    user=request.user,
                    workflow__user=request.user,
                )
            )

        except WorkflowRun.DoesNotExist:
            return Response(
                {"detail": "Workflow run not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        data = WorkflowRunSerializer(run).data

        data["step_runs"] = WorkflowStepRunSerializer(
            run.step_runs.select_related("step"),
            many=True,
        ).data

        return Response(data)


class WorkflowRunLogsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, run_id):
        try:
            run = WorkflowRun.objects.get(
                pk=run_id,
                user=request.user,
                workflow__user=request.user,
            )

        except WorkflowRun.DoesNotExist:
            return Response(
                {"detail": "Workflow run not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        logs = run.logs.select_related("step").all()

        return Response(
            WorkflowExecutionLogSerializer(
                logs,
                many=True,
            ).data
        )


class WorkflowRunCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, run_id):
        with transaction.atomic():
            run = (
                WorkflowRun.objects
                .select_for_update()
                .filter(
                    pk=run_id,
                    user=request.user,
                    workflow__user=request.user,
                )
                .first()
            )

            if run is None:
                return Response(
                    {"detail": "Workflow run not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if run.status == WorkflowRun.Status.CANCELLED:
                return Response(
                    {
                        "detail": "Workflow run is already cancelled."
                    },
                    status=status.HTTP_200_OK,
                )

            if run.status != WorkflowRun.Status.PENDING:
                return Response(
                    {
                        "detail": (
                            "Only pending runs can currently be cancelled. "
                            "Running executions require cooperative cancellation."
                        ),
                        "current_status": run.status,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            run.status = WorkflowRun.Status.CANCELLED
            run.error_message = "Workflow execution was cancelled."
            run.completed_at = timezone.now()

            run.save(
                update_fields=[
                    "status",
                    "error_message",
                    "completed_at",
                    "updated_at",
                ]
            )

            WorkflowExecutionLog.objects.create(
                run=run,
                level=WorkflowExecutionLog.Level.WARNING,
                event="workflow_cancelled",
                message="Pending workflow execution was cancelled.",
            )

        return Response(
            WorkflowRunSerializer(run).data
        )


# ============================================================
# WORKFLOW CONFIRMATION
# ============================================================

class WorkflowConfirmationDecisionView(APIView):
    """
    Approve or reject a Toolkit confirmation associated with a WorkflowRun.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, run_id, confirmation_id):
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
        confirmation_id_str = str(confirmation_id)

        with transaction.atomic():
            try:
                run = (
                    WorkflowRun.objects
                    .select_for_update()
                    .select_related("workflow")
                    .get(
                        pk=run_id,
                        user=request.user,
                        workflow__user=request.user,
                    )
                )

            except WorkflowRun.DoesNotExist:
                return Response(
                    {"detail": "Workflow run not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if run.status != WorkflowRun.Status.AWAITING_CONFIRMATION:
                return Response(
                    {
                        "detail": (
                            "Workflow run is not waiting for confirmation."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            saved_result = run.result

            if not isinstance(saved_result, dict):
                return Response(
                    {"detail": "Workflow execution result is invalid."},
                    status=status.HTTP_409_CONFLICT,
                )

            reports = saved_result.get("steps")

            if not isinstance(reports, list):
                return Response(
                    {"detail": "Workflow execution reports are invalid."},
                    status=status.HTTP_409_CONFLICT,
                )

            matching_reports = [
                report
                for report in reports
                if (
                    isinstance(report, dict)
                    and report.get("status") == "awaiting_confirmation"
                    and isinstance(report.get("result"), dict)
                    and str(
                        report["result"].get("confirmation_id", "")
                    ) == confirmation_id_str
                )
            ]

            if len(matching_reports) != 1:
                return Response(
                    {
                        "detail": (
                            "Confirmation does not belong to this workflow run."
                        )
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            step_id = matching_reports[0].get("step_id")

            if not isinstance(step_id, str):
                return Response(
                    {"detail": "Workflow step reference is invalid."},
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
                    {"detail": "Confirmation was not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            try:
                step_run = WorkflowStepRun.objects.select_for_update().get(
                    run=run,
                    step_id=step_id,
                )

            except WorkflowStepRun.DoesNotExist:
                return Response(
                    {"detail": "Workflow step run was not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if (
                step_run.status
                != WorkflowStepRun.Status.AWAITING_CONFIRMATION
            ):
                return Response(
                    {"detail": "Workflow step is not awaiting confirmation."},
                    status=status.HTTP_409_CONFLICT,
                )

            scheduled = saved_result.get(
                "scheduled_confirmations",
                [],
            )

            if not isinstance(scheduled, list):
                scheduled = []

            if decision == "approve":
                if confirmation_id_str in scheduled:
                    return Response(
                        {
                            "detail": (
                                "This confirmation has already been scheduled."
                            )
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                if confirmation.status == ToolExecutionConfirmation.Status.PENDING:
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
                            "Workflow confirmation approval failed. "
                            "RunID=%s ErrorType=%s",
                            run.pk,
                            type(exc).__name__,
                        )

                        return Response(
                            {"detail": "Confirmation could not be approved."},
                            status=status.HTTP_409_CONFLICT,
                        )

                elif confirmation.status == ToolExecutionConfirmation.Status.APPROVED:
                    decision_result = {
                        "status": ToolExecutionConfirmation.Status.APPROVED,
                    }

                else:
                    return Response(
                        {
                            "detail": "Confirmation is no longer available.",
                            "confirmation_status": confirmation.status,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                scheduled.append(confirmation_id_str)
                saved_result["scheduled_confirmations"] = scheduled
                run.result = saved_result

                run.save(
                    update_fields=["result", "updated_at"]
                )

                transaction.on_commit(
                    lambda run_id=str(run.pk),
                    confirmation_id=confirmation_id_str:
                    resume_workflow_after_confirmation.delay(
                        run_id,
                        confirmation_id,
                    )
                )

                WorkflowExecutionLog.objects.create(
                    run=run,
                    step=step_run.step,
                    event="confirmation_approved",
                    message="Workflow confirmation approved.",
                    metadata={
                        "confirmation_id": confirmation_id_str,
                        "step_id": step_id,
                    },
                )

                return Response(
                    {
                        "detail": (
                            "Confirmation approved. Workflow resumption scheduled."
                        ),
                        "run_id": str(run.pk),
                        "confirmation_id": confirmation_id_str,
                        "confirmation_status": decision_result["status"],
                        "run_status": run.status,
                    },
                    status=status.HTTP_202_ACCEPTED,
                )

            if confirmation.status != ToolExecutionConfirmation.Status.PENDING:
                return Response(
                    {
                        "detail": "Only pending confirmations can be rejected.",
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
                    "Workflow confirmation rejection failed. "
                    "RunID=%s ErrorType=%s",
                    run.pk,
                    type(exc).__name__,
                )

                return Response(
                    {"detail": "Confirmation could not be rejected."},
                    status=status.HTTP_409_CONFLICT,
                )

            has_completed_step = WorkflowStepRun.objects.filter(
                run=run,
                status=WorkflowStepRun.Status.COMPLETED,
            ).exists()

            final_status = (
                WorkflowRun.Status.PARTIALLY_COMPLETED
                if has_completed_step
                else WorkflowRun.Status.FAILED
            )

            now = timezone.now()

            step_run.status = WorkflowStepRun.Status.FAILED
            step_run.error_message = (
                "The user rejected the required operation."
            )
            step_run.completed_at = now

            step_run.save(
                update_fields=[
                    "status",
                    "error_message",
                    "completed_at",
                    "updated_at",
                ]
            )

            run.status = final_status
            run.error_message = (
                "A required operation was rejected by the user."
            )
            run.completed_at = now
            run.result = {
                **saved_result,
                "status": final_status,
                "message": "A required operation was rejected by the user.",
            }

            run.save(
                update_fields=[
                    "status",
                    "error_message",
                    "completed_at",
                    "result",
                    "updated_at",
                ]
            )

            WorkflowExecutionLog.objects.create(
                run=run,
                step=step_run.step,
                level=WorkflowExecutionLog.Level.WARNING,
                event="confirmation_rejected",
                message="Workflow confirmation rejected by the user.",
                metadata={
                    "confirmation_id": confirmation_id_str,
                    "step_id": step_id,
                },
            )

            return Response(
                {
                    "detail": "Operation rejected. Workflow execution stopped.",
                    "run_id": str(run.pk),
                    "confirmation_id": confirmation_id_str,
                    "confirmation_status": (
                        ToolExecutionConfirmation.Status.REJECTED
                    ),
                    "run_status": run.status,
                },
                status=status.HTTP_200_OK,
            )


# ============================================================
# WORKFLOW SCHEDULES
# ============================================================

class WorkflowScheduleListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workflow_id):
        schedules = (
            WorkflowSchedule.objects
            .filter(
                workflow_id=workflow_id,
                workflow__user=request.user,
                user=request.user,
            )
            .order_by("-created_at")
        )

        return Response(
            WorkflowScheduleSerializer(
                schedules,
                many=True,
            ).data
        )

    def post(self, request, workflow_id):
        workflow = get_object_or_404(
            Workflow,
            pk=workflow_id,
            user=request.user,
        )

        if workflow.status != Workflow.Status.ACTIVE:
            return Response(
                {"detail": "Workflow must be active."},
                status=status.HTTP_409_CONFLICT,
            )

        serializer = WorkflowScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        schedule = serializer.save(
            workflow=workflow,
            user=request.user,
        )

        initialize_schedule(schedule)
        schedule.refresh_from_db()

        return Response(
            WorkflowScheduleSerializer(schedule).data,
            status=status.HTTP_201_CREATED,
        )


class WorkflowScheduleDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, workflow_id, schedule_id):
        return get_object_or_404(
            WorkflowSchedule.objects.select_related("workflow"),
            pk=schedule_id,
            workflow_id=workflow_id,
            workflow__user=request.user,
            user=request.user,
        )

    def get(self, request, workflow_id, schedule_id):
        schedule = self.get_object(
            request,
            workflow_id,
            schedule_id,
        )

        return Response(
            WorkflowScheduleSerializer(schedule).data
        )

    def patch(self, request, workflow_id, schedule_id):
        with transaction.atomic():
            schedule = (
                WorkflowSchedule.objects
                .select_for_update()
                .select_related("workflow")
                .filter(
                    pk=schedule_id,
                    workflow_id=workflow_id,
                    workflow__user=request.user,
                    user=request.user,
                )
                .first()
            )

            if schedule is None:
                return Response(
                    {"detail": "Not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if (
                schedule.is_active
                and schedule.workflow.status != Workflow.Status.ACTIVE
            ):
                return Response(
                    {"detail": "Workflow must be active."},
                    status=status.HTTP_409_CONFLICT,
                )

            serializer = WorkflowScheduleSerializer(
                schedule,
                data=request.data,
                partial=True,
            )

            serializer.is_valid(raise_exception=True)
            schedule = serializer.save()

            if schedule.is_active:
                initialize_schedule(schedule)

            schedule.refresh_from_db()

        return Response(
            WorkflowScheduleSerializer(schedule).data
        )

    def delete(self, request, workflow_id, schedule_id):
        schedule = self.get_object(
            request,
            workflow_id,
            schedule_id,
        )

        if schedule.executions.exists():
            return Response(
                {
                    "detail": (
                        "Schedules with execution history cannot be deleted."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        schedule.delete()

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


class WorkflowScheduleStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workflow_id, schedule_id):
        schedule = get_object_or_404(
            WorkflowSchedule.objects.select_related("workflow"),
            pk=schedule_id,
            workflow_id=workflow_id,
            workflow__user=request.user,
            user=request.user,
        )

        is_active = request.data.get("is_active")

        if type(is_active) is not bool:
            return Response(
                {"detail": "is_active must be a boolean."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if is_active:
            if schedule.workflow.status != Workflow.Status.ACTIVE:
                return Response(
                    {"detail": "Workflow must be active."},
                    status=status.HTTP_409_CONFLICT,
                )

            schedule.is_active = True
            initialize_schedule(schedule)

        else:
            schedule.is_active = False

            schedule.save(
                update_fields=[
                    "is_active",
                    "updated_at",
                ]
            )

        schedule.refresh_from_db()

        return Response(
            WorkflowScheduleSerializer(schedule).data
        )


class WorkflowScheduleExecutionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, workflow_id, schedule_id):
        schedule = get_object_or_404(
            WorkflowSchedule.objects.filter(
                workflow_id=workflow_id,
                workflow__user=request.user,
                user=request.user,
            ),
            pk=schedule_id,
        )

        executions = (
            WorkflowScheduleExecution.objects
            .filter(schedule=schedule)
            .select_related("workflow_run")
            .order_by("-scheduled_for")
        )

        serializer = WorkflowScheduleExecutionSerializer(
            executions,
            many=True,
        )

        return Response(serializer.data)
