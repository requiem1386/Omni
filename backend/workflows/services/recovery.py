
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from workflows.models import WorkflowScheduleExecution
from workflows.services.dispatch import _enqueue_workflow_run


def recover_stale_workflow_dispatches(
    now=None,
    stale_after=timedelta(minutes=5),
    batch_size=100,
):
    """
    Recover schedule executions that were not successfully dispatched.

    QUEUED:
        Old queued executions that were never claimed.

    DISPATCHING:
        Executions whose dispatcher process may have crashed.
    """

    now = now or timezone.now()

    if timezone.is_naive(now):
        raise ValueError("now must be timezone-aware.")

    if stale_after.total_seconds() <= 0:
        raise ValueError("stale_after must be positive.")

    if batch_size < 1:
        raise ValueError("batch_size must be positive.")

    stale_before = now - stale_after

    candidates = (
        WorkflowScheduleExecution.objects
        .filter(workflow_run__isnull=False)
        .filter(
            Q(
                status=WorkflowScheduleExecution.Status.QUEUED,
                created_at__lte=stale_before,
            )
            |
            Q(
                status=WorkflowScheduleExecution.Status.DISPATCHING,
                dispatch_started_at__lt=stale_before,
            )
        )
        .order_by("created_at")[:batch_size]
    )

    execution_data = list(
        candidates.values_list(
            "pk",
            "workflow_run_id",
        )
    )

    results = {
        "checked": len(execution_data),
        "dispatched": 0,
        "failed": 0,
        "skipped": 0,
    }

    for execution_id, run_id in execution_data:
        result = _enqueue_workflow_run(
            execution_id=execution_id,
            run_id=run_id,
            allow_stale=True,
            stale_before=stale_before,
        )

        if result == "dispatched":
            results["dispatched"] += 1
        elif result == "failed":
            results["failed"] += 1
        else:
            results["skipped"] += 1

    return results
