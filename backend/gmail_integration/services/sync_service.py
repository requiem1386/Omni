import logging
import uuid

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailSyncState,
)
from gmail_integration.services.message_service import (
    GmailMessageService,
)
from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)


logger = logging.getLogger(__name__)


class GmailSyncService:
    """
    Resumable, page-based initial Gmail synchronization.

    A page checkpoint is committed only after every message in that
    page has been securely stored.

    The lock is a renewable lease. A worker that loses its lease
    must stop processing and must not commit the page checkpoint.
    """

    PAGE_SIZE = 100
    LOCK_TTL_SECONDS = 300
    INITIAL_QUERY = "newer_than:30d"

    @classmethod
    def _acquire_lock(cls, connection_id):
        now = timezone.now()
        token = uuid.uuid4().hex
        expires_at = now + timedelta(
            seconds=cls.LOCK_TTL_SECONDS
        )

        with transaction.atomic():
            state, _ = GmailSyncState.objects.get_or_create(
                connection_id=connection_id,
            )

            if (
                state.initial_sync_status
                == GmailSyncState.InitialSyncStatus.COMPLETED
            ):
                return None, "completed"

            if (
                state.initial_sync_status
                == GmailSyncState.InitialSyncStatus.RECONCILING
            ):
                return None, "reconciling"

            updated = (
                GmailSyncState.objects
                .filter(connection_id=connection_id)
                .filter(
                    Q(sync_lock_token="")
                    | Q(sync_lock_expires_at__isnull=True)
                    | Q(sync_lock_expires_at__lt=now)
                )
                .update(
                    sync_lock_token=token,
                    sync_lock_expires_at=expires_at,
                    initial_sync_status=(
                        GmailSyncState.InitialSyncStatus.IN_PROGRESS
                    ),
                    initial_sync_started_at=(
                        state.initial_sync_started_at or now
                    ),
                    last_error="",
                    updated_at=now,
                )
            )

            if updated != 1:
                return None, "locked"

        return token, "acquired"

    @classmethod
    def _renew_lock(cls, connection_id, token):
        """
        Extend the lease only while this worker still owns an
        unexpired lock.
        """
        now = timezone.now()
        new_expiry = now + timedelta(
            seconds=cls.LOCK_TTL_SECONDS
        )

        updated = GmailSyncState.objects.filter(
            connection_id=connection_id,
            sync_lock_token=token,
            sync_lock_expires_at__gt=now,
        ).update(
            sync_lock_expires_at=new_expiry,
            updated_at=now,
        )

        return updated == 1

    @classmethod
    def _release_lock(
        cls,
        connection_id,
        token,
        *,
        status=None,
        error="",
        next_page_token=None,
        completed_at=None,
    ):
        now = timezone.now()

        updates = {
            "sync_lock_token": "",
            "sync_lock_expires_at": None,
            "last_error": error,
            "updated_at": now,
        }

        if status is not None:
            updates["initial_sync_status"] = status

        if next_page_token is not None:
            updates["next_page_token"] = next_page_token

        if completed_at is not None:
            updates["initial_sync_completed_at"] = completed_at

        return GmailSyncState.objects.filter(
            connection_id=connection_id,
            sync_lock_token=token,
            sync_lock_expires_at__gt=now,
        ).update(**updates)

    @classmethod
    def sync_initial_page(cls, connection_id):
        """
        Process at most one page of the initial 30-day sync.
        Returns a JSON-serializable status dictionary.
        """

        try:
            connection = GmailConnection.objects.get(
                pk=connection_id,
            )
        except (
            GmailConnection.DoesNotExist,
            ValueError,
            TypeError,
        ):
            return {
                "status": "error",
                "message": "Gmail connection was not found.",
            }

        if connection.status != GmailConnection.Status.CONNECTED:
            return {
                "status": "error",
                "message": "Gmail connection is not active.",
            }

        token, lock_status = cls._acquire_lock(
            connection.pk,
        )

        if lock_status != "acquired":
            return {
                "status": lock_status,
                "connection_id": str(connection.pk),
            }

        try:
            state = GmailSyncState.objects.get(
                connection=connection,
            )

            if (
                not state.last_history_id
                or not state.last_history_id.isdigit()
            ):
                raise ValueError(
                    "Initial Gmail history cursor is missing or invalid."
                )

            page = GmailMessageService.list_messages(
                connection=connection,
                query=cls.INITIAL_QUERY,
                max_results=cls.PAGE_SIZE,
                page_token=state.next_page_token or None,
            )

            messages = page["messages"]
            stored_count = 0

            for item in messages:
                # Renew before each message. If another worker has
                # acquired the lease, this worker must stop.
                if not cls._renew_lock(connection.pk, token):
                    return {
                        "status": "lock_lost",
                        "connection_id": str(connection.pk),
                        "stored_count": stored_count,
                    }

                normalized = GmailMessageService.get_message(
                    connection=connection,
                    message_id=item["id"],
                )

                GmailMessageStorageService.save_message(
                    connection=connection,
                    normalized_message=normalized,
                    history_id=normalized.get("history_id", ""),
                )

                stored_count += 1

            # Renew once more before committing the page checkpoint.
            if not cls._renew_lock(connection.pk, token):
                return {
                    "status": "lock_lost",
                    "connection_id": str(connection.pk),
                    "stored_count": stored_count,
                }

            next_page_token = page["next_page_token"]

            if next_page_token:
                status = (
                    GmailSyncState.InitialSyncStatus.IN_PROGRESS
                )
            else:
                # History reconciliation is a separate phase.
                status = (
                    GmailSyncState.InitialSyncStatus.RECONCILING
                )

            released = cls._release_lock(
                connection.pk,
                token,
                status=status,
                next_page_token=next_page_token or "",
            )

            if released != 1:
                return {
                    "status": "lock_lost",
                    "connection_id": str(connection.pk),
                    "stored_count": stored_count,
                }

            return {
                "status": status,
                "connection_id": str(connection.pk),
                "stored_count": stored_count,
                "next_page_available": bool(next_page_token),
                "result_size_estimate": page[
                    "result_size_estimate"
                ],
            }

        except Exception as exc:
            logger.exception(
                "Gmail initial sync page failed. "
                "ConnectionID=%s ErrorType=%s",
                connection.pk,
                type(exc).__name__,
            )

            cls._release_lock(
                connection.pk,
                token,
                status=GmailSyncState.InitialSyncStatus.FAILED,
                error=(
                    "Initial synchronization failed: "
                    f"{type(exc).__name__}"
                ),
            )

            return {
                "status": "error",
                "connection_id": str(connection.pk),
                "error_type": type(exc).__name__,
                "message": "Initial Gmail synchronization failed.",
            }
