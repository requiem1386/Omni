
import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from workflows.models import (
    WorkflowRun,
    WorkflowExecutionLog,
)
from workflows.services.execution import (
    WorkflowExecutionService,
    WorkflowExecutionError,
)

logger = logging.getLogger(__name__)


def _mark_unhandled_run_failure(run_id, *, error_type):
    """
    Mark a run as failed only when it is still pending or running.

    Never overwrite a state already persisted by the execution service,
    such as completed, awaiting_confirmation, or needs_user_input.
    """
    now = timezone.now()

    with transaction.atomic():
        run = (
            WorkflowRun.objects
            .select_for_update()
            .filter(
                pk=run_id,
                status__in=[
                    WorkflowRun.Status.PENDING,
                    WorkflowRun.Status.RUNNING,
                ],
            )
            .first()
        )

        if run is None:
            return False

        run.status = WorkflowRun.Status.FAILED
        run.error_message = "Workflow execution failed."
        run.result = {
            "status": "failed",
            "message": "Workflow execution failed.",
        }
        run.completed_at = now

        run.save(
            update_fields=[
                "status",
                "error_message",
                "result",
                "completed_at",
                "updated_at",
            ]
        )

        WorkflowExecutionLog.objects.create(
            run=run,
            level=WorkflowExecutionLog.Level.ERROR,
            event="workflow_failed",
            message="Workflow execution failed.",
            metadata={
                "error_type": error_type,
                "source": "celery_task",
            },
        )

        return True


@shared_task(
    bind=True,
    max_retries=0,
    name="workflows.execute_workflow_run",
)
def execute_workflow_run(self, run_id):
    """
    Execute one pending WorkflowRun.

    The execution service owns the atomic claim. Repeated Celery
    deliveries must not execute a run that has already left PENDING.
    """
    try:
        run = (
            WorkflowRun.objects
            .select_related("workflow", "user")
            .get(pk=run_id)
        )
    except WorkflowRun.DoesNotExist:
        logger.warning(
            "Workflow run not found. RunID=%s",
            run_id,
        )
        return {
            "status": "error",
            "message": "Workflow run not found.",
            "run_id": str(run_id),
        }

    if run.status != WorkflowRun.Status.PENDING:
        return {
            "status": "skipped",
            "message": "Workflow run is not pending.",
            "run_id": str(run.pk),
            "current_status": run.status,
        }

    try:
        executed_run = WorkflowExecutionService.execute(
            workflow=run.workflow,
            user=run.user,
            context=run.context,
            run=run,
        )

        return {
            "status": executed_run.status,
            "run_id": str(executed_run.pk),
        }

    except WorkflowExecutionError as exc:
        logger.warning(
            "Workflow execution rejected. RunID=%s ErrorType=%s",
            run_id,
            type(exc).__name__,
        )

        _mark_unhandled_run_failure(
            run_id,
            error_type=type(exc).__name__,
        )

    except Exception as exc:
        logger.exception(
            "Unexpected workflow task failure. RunID=%s ErrorType=%s",
            run_id,
            type(exc).__name__,
        )

        _mark_unhandled_run_failure(
            run_id,
            error_type=type(exc).__name__,
        )

    try:
        run = WorkflowRun.objects.get(pk=run_id)

        return {
            "status": run.status,
            "run_id": str(run.pk),
            "message": "Workflow task could not complete normally.",
        }

    except WorkflowRun.DoesNotExist:
        return {
            "status": "error",
            "run_id": str(run_id),
            "message": "Workflow run no longer exists.",
        }


@shared_task(
    bind=True,
    max_retries=0,
    name="workflows.resume_workflow_after_confirmation",
)
def resume_workflow_after_confirmation(
    self,
    run_id,
    confirmation_id,
):
    """
    Resume a workflow after its owner approves a Toolkit confirmation.

    Both IDs are required because a confirmation must be validated
    against the exact workflow run that requested it.
    """
    from workflows.services.resume import WorkflowResumeService

    try:
        result = WorkflowResumeService.resume(
            run_id=run_id,
            confirmation_id=confirmation_id,
        )

        if isinstance(result, dict):
            if result.get("status") in {"error", "failed"}:
                logger.warning(
                    "Workflow resume did not complete. "
                    "RunID=%s ConfirmationID=%s Status=%s",
                    run_id,
                    confirmation_id,
                    result.get("status"),
                )

            return result

        logger.error(
            "Workflow resume service returned an invalid result. "
            "RunID=%s ConfirmationID=%s",
            run_id,
            confirmation_id,
        )

        return {
            "status": "error",
            "run_id": str(run_id),
            "message": "Workflow resume returned an invalid result.",
        }

    except Exception as exc:
        logger.exception(
            "Unexpected workflow resume task failure. "
            "RunID=%s ConfirmationID=%s ErrorType=%s",
            run_id,
            confirmation_id,
            type(exc).__name__,
        )

        return {
            "status": "error",
            "run_id": str(run_id),
            "message": "Workflow resume task failed.",
            "error_type": type(exc).__name__,
        }


@shared_task(
    bind=True,
    max_retries=0,
    name="workflows.dispatch_due_workflow_schedules",
)
def dispatch_due_workflow_schedules(self):
    """
    Periodically dispatch all due workflow schedules.
    """
    from workflows.services.dispatch import (
        dispatch_due_workflow_schedules as dispatch_service,
    )

    try:
        result = dispatch_service()

        logger.info(
            "Workflow schedule dispatch completed. "
            "Checked=%s Dispatched=%s Failed=%s Duplicate=%s",
            result["checked"],
            result["dispatched"],
            result["failed"],
            result["duplicate"],
        )

        return result

    except Exception as exc:
        logger.exception(
            "Workflow schedule dispatcher failed. ErrorType=%s",
            type(exc).__name__,
        )

        return {
            "status": "error",
            "message": "Workflow schedule dispatcher failed.",
            "error_type": type(exc).__name__,
        }

@shared_task(
    bind=True,
    max_retries=0,
    name="workflows.recover_stale_workflow_dispatches",
)
def recover_stale_workflow_dispatches(self):
    from workflows.services.recovery import (
        recover_stale_workflow_dispatches as recovery_service,
    )

    try:
        result = recovery_service()

        logger.info(
            "Workflow dispatch recovery completed: %s",
            result,
        )

        return result

    except Exception as exc:
        logger.exception(
            "Workflow dispatch recovery failed."
        )

        return {
            "status": "error",
            "message": str(exc),
            "error_type": type(exc).__name__,
        }