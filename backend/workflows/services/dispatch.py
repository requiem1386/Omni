
import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from workflows.models import (
    Workflow,
    WorkflowRun,
    WorkflowSchedule,
    WorkflowScheduleExecution,
    WorkflowExecutionLog,
)

logger = logging.getLogger(__name__)


def _mark_dispatch_failed(execution_id, run_id, error):
    """
    Mark a scheduled execution and its pending workflow run as failed.
    """
    error_message = str(error)

    with transaction.atomic():
        execution = (
            WorkflowScheduleExecution.objects
            .select_for_update()
            .filter(pk=execution_id)
            .first()
        )

        if execution is None:
            return False

        if execution.status not in (
            WorkflowScheduleExecution.Status.QUEUED,
            WorkflowScheduleExecution.Status.DISPATCHING,
        ):
            return False

        execution.status = WorkflowScheduleExecution.Status.FAILED
        execution.error_message = error_message

        execution.save(
            update_fields=[
                "status",
                "error_message",
            ]
        )

        run = (
            WorkflowRun.objects
            .select_for_update()
            .filter(pk=run_id)
            .first()
        )

        if run and run.status == WorkflowRun.Status.PENDING:
            run.status = WorkflowRun.Status.FAILED
            run.error_message = "Scheduled workflow dispatch failed."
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
                level=WorkflowExecutionLog.Level.ERROR,
                event="schedule_dispatch_failed",
                message="Scheduled workflow dispatch failed.",
                metadata={
                    "execution_id": str(execution_id),
                    "error": error_message[:1000],
                },
            )

        return True


def _claim_execution(execution_id, *, now=None, allow_stale=False,
                     stale_before=None):
    """
    Atomically claim a QUEUED execution.

    When allow_stale is True, an expired DISPATCHING execution can
    also be reclaimed by the recovery service.
    """
    now = now or timezone.now()

    eligible = Q(
        pk=execution_id,
        status=WorkflowScheduleExecution.Status.QUEUED,
    )

    if allow_stale and stale_before is not None:
        eligible |= Q(
            pk=execution_id,
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            dispatch_started_at__lt=stale_before,
        )

    return (
        WorkflowScheduleExecution.objects
        .filter(eligible)
        .update(
            status=WorkflowScheduleExecution.Status.DISPATCHING,
            dispatch_started_at=now,
            error_message="",
        )
    ) == 1



def _enqueue_workflow_run(
    execution_id,
    run_id,
    already_claimed=False,
    allow_stale=False,
    stale_before=None,
):
    """
    Enqueue a workflow run and persist the actual dispatch result.

    Returns:
        dispatched
        failed
        skipped
    """
    from workflows.tasks import execute_workflow_run

    if not already_claimed:
        claimed = _claim_execution(
            execution_id,
            allow_stale=allow_stale,
            stale_before=stale_before,
        )

        if not claimed:
            return "skipped"

    try:
        execution = (
            WorkflowScheduleExecution.objects
            .filter(
                pk=execution_id,
                status=WorkflowScheduleExecution.Status.DISPATCHING,
            )
            .first()
        )

        if execution is None:
            return "skipped"

        if execution.workflow_run_id != run_id:
            raise ValueError(
                "Execution does not belong to the specified workflow run."
            )

        run = WorkflowRun.objects.filter(pk=run_id).first()

        if run is None:
            raise ValueError("Workflow run does not exist.")

        if run.status != WorkflowRun.Status.PENDING:
            WorkflowScheduleExecution.objects.filter(
                pk=execution_id,
                status=WorkflowScheduleExecution.Status.DISPATCHING,
            ).update(
                status=WorkflowScheduleExecution.Status.DISPATCHED,
                dispatched_at=timezone.now(),
            )
            return "skipped"

        execute_workflow_run.delay(str(run_id))

        WorkflowScheduleExecution.objects.filter(
            pk=execution_id,
            status=WorkflowScheduleExecution.Status.DISPATCHING,
        ).update(
            status=WorkflowScheduleExecution.Status.DISPATCHED,
            dispatched_at=timezone.now(),
        )

        return "dispatched"

    except Exception as exc:
        logger.exception(
            "Failed to enqueue scheduled workflow run %s",
            run_id,
        )

        _mark_dispatch_failed(
            execution_id,
            run_id,
            exc,
        )

        return "failed"


def _process_due_schedule(
    schedule_id,
    now,
    on_dispatch_result=None,
):
    """
    Process one due schedule.
    """
    with transaction.atomic():
        schedule = (
            WorkflowSchedule.objects
            .select_for_update()
            .select_related("workflow")
            .filter(
                pk=schedule_id,
                is_active=True,
                next_run_at__lte=now,
            )
            .first()
        )

        if schedule is None:
            return "skipped"

        scheduled_for = schedule.next_run_at

        try:
            execution = WorkflowScheduleExecution.objects.create(
                schedule=schedule,
                scheduled_for=scheduled_for,
                status=WorkflowScheduleExecution.Status.QUEUED,
            )

        except IntegrityError:
            return "duplicate"

        if schedule.workflow.status != Workflow.Status.ACTIVE:
            execution.status = WorkflowScheduleExecution.Status.FAILED
            execution.error_message = "Workflow is not active."

            execution.save(
                update_fields=[
                    "status",
                    "error_message",
                ]
            )

            result = "failed"

        else:
            run = WorkflowRun.objects.create(
                workflow=schedule.workflow,
                user=schedule.user,
                status=WorkflowRun.Status.PENDING,
                context=schedule.context or {},
            )

            execution.workflow_run = run
            execution.save(
                update_fields=["workflow_run"]
            )

            def enqueue_callback(
                execution_id=execution.pk,
                run_id=run.pk,
                result_callback=on_dispatch_result,
            ):
                dispatch_result = _enqueue_workflow_run(
                    execution_id,
                    run_id,
                )

                if result_callback is not None:
                    result_callback(dispatch_result)

            transaction.on_commit(enqueue_callback)

            result = "dispatched"

        from workflows.services.scheduling import (
            calculate_next_run_at,
            WorkflowScheduleError,
        )

        try:
            next_run = calculate_next_run_at(
                schedule,
                after=scheduled_for,
            )

        except WorkflowScheduleError:
            logger.exception(
                "Could not calculate next occurrence for schedule %s",
                schedule.pk,
            )
            next_run = None

        schedule.last_run_at = scheduled_for
        schedule.next_run_at = next_run

        if next_run is None:
            schedule.is_active = False

        schedule.save(
            update_fields=[
                "last_run_at",
                "next_run_at",
                "is_active",
                "updated_at",
            ]
        )

        return result


def dispatch_due_workflow_schedules(
    now=None,
    batch_size=100,
):
    """
    Dispatch all due workflow schedules.
    """
    now = now or timezone.now()

    due_ids = list(
        WorkflowSchedule.objects.filter(
            is_active=True,
            next_run_at__lte=now,
        )
        .order_by("next_run_at")
        .values_list("pk", flat=True)[:batch_size]
    )

    results = {
        "checked": len(due_ids),
        "dispatched": 0,
        "failed": 0,
        "duplicate": 0,
        "skipped": 0,
    }

    def record_dispatch_result(dispatch_result):
        if dispatch_result in ("dispatched", "failed"):
            results[dispatch_result] += 1
        elif dispatch_result == "skipped":
            results["skipped"] += 1

    for schedule_id in due_ids:
        try:
            result = _process_due_schedule(
                schedule_id,
                now,
                on_dispatch_result=record_dispatch_result,
            )

            if result != "dispatched":
                results[result] += 1

        except Exception:
            logger.exception(
                "Error processing workflow schedule %s",
                schedule_id,
            )

            results["failed"] += 1

    return results
