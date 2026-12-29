from datetime import timedelta

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailSyncState,
)
from gmail_integration.services.sync_service import GmailSyncService
from gmail_integration.services.history_service import GmailHistoryService


@shared_task(
    bind=True,
    max_retries=0,
    name="gmail_integration.sync_initial_page",
)
def sync_gmail_initial_page(self, connection_id):
    """
    Process one initial-sync page and enqueue the next page when needed.
    """
    result = GmailSyncService.sync_initial_page(connection_id)
    status = result.get("status")

    if status == GmailSyncState.InitialSyncStatus.IN_PROGRESS:
        sync_gmail_initial_page.apply_async(
            args=[str(connection_id)],
            countdown=2,
        )

    elif status == GmailSyncState.InitialSyncStatus.RECONCILING:
        sync_gmail_history.apply_async(
            args=[str(connection_id)],
            countdown=2,
        )

    return result


@shared_task(
    bind=True,
    max_retries=0,
    name="gmail_integration.sync_history_page",
)
def sync_gmail_history(self, connection_id):
    """
    Process one History API page and enqueue subsequent pages.
    """
    result = GmailHistoryService.sync_page(connection_id)

    if result.get("status") == "more_pages":
        sync_gmail_history.apply_async(
            args=[str(connection_id)],
            countdown=2,
        )

    return result


@shared_task(
    bind=True,
    max_retries=0,
    name="gmail_integration.start_sync",
)
def start_gmail_sync(self, connection_id):
    """
    Select the correct synchronization phase for a Gmail connection.
    """
    state = GmailSyncState.objects.filter(
        connection_id=connection_id,
    ).first()

    connection_exists = GmailConnection.objects.filter(
        pk=connection_id,
        status=GmailConnection.Status.CONNECTED,
    ).exists()

    if not connection_exists or state is None:
        return {"status": "connection_unavailable"}

    if state.initial_sync_status in (
        GmailSyncState.InitialSyncStatus.PENDING,
        GmailSyncState.InitialSyncStatus.IN_PROGRESS,
    ):
        sync_gmail_initial_page.apply_async(
            args=[str(connection_id)],
        )
        return {
            "status": "initial_sync_queued",
            "connection_id": str(connection_id),
        }

    if state.initial_sync_status in (
        GmailSyncState.InitialSyncStatus.RECONCILING,
        GmailSyncState.InitialSyncStatus.COMPLETED,
    ):
        sync_gmail_history.apply_async(
            args=[str(connection_id)],
        )
        return {
            "status": "history_sync_queued",
            "connection_id": str(connection_id),
        }

    return {
        "status": "not_scheduled",
        "sync_status": state.initial_sync_status,
    }


@shared_task(
    bind=True,
    max_retries=0,
    name="gmail_integration.dispatch_syncs",
)
def dispatch_gmail_syncs(self):
    """
    Periodically dispatch eligible Gmail synchronization jobs.

    Expired History cursors and failed initial syncs are deliberately
    excluded from automatic retries.
    """
    now = timezone.now()
    stale_before = now - timedelta(seconds=60)

    eligible_states = (
        GmailSyncState.objects
        .filter(
            connection__status=GmailConnection.Status.CONNECTED,
        )
        .filter(
            Q(
                initial_sync_status__in=[
                    GmailSyncState.InitialSyncStatus.PENDING,
                    GmailSyncState.InitialSyncStatus.IN_PROGRESS,
                    GmailSyncState.InitialSyncStatus.RECONCILING,
                ]
            )
            | Q(
                initial_sync_status=(
                    GmailSyncState.InitialSyncStatus.COMPLETED
                ),
                last_synced_at__lte=stale_before,
            )
        )
        .filter(
            Q(sync_lock_token="")
            | Q(sync_lock_expires_at__isnull=True)
            | Q(sync_lock_expires_at__lte=now)
        )
        .filter(last_error="")
        .values_list("connection_id", flat=True)
    )

    dispatched = 0

    for connection_id in eligible_states.iterator():
        start_gmail_sync.apply_async(
            args=[str(connection_id)],
        )
        dispatched += 1

    return {
        "status": "completed",
        "dispatched": dispatched,
    }

@shared_task(
    bind=True,
    max_retries=0,
    name="gmail_integration.analyze_message",
)
def analyze_gmail_message(self, connection_id, message_id):
    """
    Analyze exactly one stored Gmail message.
    No automatic bulk processing or external actions.
    """
    connection = GmailConnection.objects.filter(
        pk=connection_id,
        status=GmailConnection.Status.CONNECTED,
    ).first()

    if connection is None:
        return {"status": "connection_unavailable"}

    from gmail_integration.models import GmailMessage
    from gmail_integration.services.analysis_service import (
        GmailAnalysisError,
        GmailAnalysisService,
    )

    message_exists = GmailMessage.objects.filter(
        connection=connection,
        message_id=message_id,
    ).exists()

    if not message_exists:
        return {"status": "message_not_found"}

    try:
        analysis = GmailAnalysisService().analyze_message(
            connection=connection,
            message_id=message_id,
        )

        return {
            "status": "analyzed",
            "connection_id": str(connection.pk),
            "message_id": message_id,
            "category": analysis["category"],
            "importance": analysis["importance"],
        }

    except GmailAnalysisError:
        return {
            "status": "analysis_failed",
            "connection_id": str(connection.pk),
            "message_id": message_id,
        }

