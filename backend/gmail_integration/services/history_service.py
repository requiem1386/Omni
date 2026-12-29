import logging
import re
import secrets
from datetime import timedelta

import requests

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailMessage,
    GmailSyncState,
)
from gmail_integration.services.message_service import (
    GmailMessageService,
    GMAIL_API_BASE_URL,
)
from gmail_integration.services.token_service import GmailTokenService


logger = logging.getLogger(__name__)


class HistoryCursorExpired(Exception):
    """Raised when Gmail no longer accepts the stored History API cursor."""


class GmailHistoryService:
    HTTP_TIMEOUT = 20
    PAGE_SIZE = 500
    LOCK_TTL_SECONDS = 300
    MAX_PAGE_TOKEN_LENGTH = 4096
    MAX_HISTORY_ITEMS = 5000

    HISTORY_TYPES = (
        "messageAdded",
        "messageDeleted",
        "labelAdded",
        "labelRemoved",
    )

    @classmethod
    def _request_history(cls, connection, start_history_id, page_token=None):
        GmailMessageService._validate_connection(connection)

        if (
            not isinstance(start_history_id, str)
            or not start_history_id.isdigit()
        ):
            raise ValidationError("The Gmail History cursor is invalid.")

        if page_token is not None and (
            not isinstance(page_token, str)
            or not page_token
            or len(page_token) > cls.MAX_PAGE_TOKEN_LENGTH
        ):
            raise ValidationError("The Gmail History page token is invalid.")

        access_token = GmailTokenService.refresh_access_token(connection)

        params = [
            ("startHistoryId", start_history_id),
            ("maxResults", cls.PAGE_SIZE),
        ]
        params.extend(
            ("historyTypes", history_type)
            for history_type in cls.HISTORY_TYPES
        )

        if page_token:
            params.append(("pageToken", page_token))

        try:
            response = requests.get(
                f"{GMAIL_API_BASE_URL}/history",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
                params=params,
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise ValidationError(
                "Could not communicate with Gmail History API."
            ) from exc

        if response.status_code == 404:
            raise HistoryCursorExpired()

        if response.status_code in (401, 403):
            raise ValidationError(
                "Gmail rejected the History API request."
            )

        if response.status_code == 429 or response.status_code >= 500:
            raise ValidationError(
                "Gmail History API is temporarily unavailable."
            )

        if response.status_code != 200:
            raise ValidationError(
                "Gmail History API returned an unexpected response."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ValidationError(
                "Gmail History API returned invalid JSON."
            ) from exc

        if not isinstance(data, dict):
            raise ValidationError(
                "Gmail History API returned an invalid payload."
            )

        return data

    @classmethod
    def _extract_events(cls, data):
        history = data.get("history", [])

        if not isinstance(history, list):
            raise ValidationError("Gmail returned invalid History events.")

        if len(history) > cls.MAX_HISTORY_ITEMS:
            raise ValidationError("Gmail returned too many History events.")

        changed_ids = set()
        deleted_ids = set()

        event_fields = (
            ("messagesAdded", changed_ids),
            ("labelsAdded", changed_ids),
            ("labelsRemoved", changed_ids),
            ("messagesDeleted", deleted_ids),
        )

        for history_item in history:
            if not isinstance(history_item, dict):
                raise ValidationError("Gmail returned an invalid History item.")

            for field_name, target_set in event_fields:
                events = history_item.get(field_name, [])

                if not isinstance(events, list):
                    raise ValidationError(
                        "Gmail returned an invalid History event list."
                    )

                for event in events:
                    if not isinstance(event, dict):
                        raise ValidationError(
                            "Gmail returned an invalid History event."
                        )

                    message = event.get("message")

                    if not isinstance(message, dict):
                        raise ValidationError(
                            "Gmail returned an invalid History message."
                        )

                    message_id = message.get("id")

                    if (
                        not isinstance(message_id, str)
                        or not message_id
                        or len(message_id)
                        > GmailMessageService.MAX_MESSAGE_ID_LENGTH
                        or not re.fullmatch(r"[A-Za-z0-9_-]+", message_id)
                    ):
                        raise ValidationError(
                            "Gmail returned an invalid message identifier."
                        )

                    target_set.add(message_id)

        # If an ID appears in both sets, deletion takes precedence.
        changed_ids.difference_update(deleted_ids)

        return changed_ids, deleted_ids

    @classmethod
    def _acquire_lock(cls, connection_id):
        now = timezone.now()
        token = secrets.token_urlsafe(32)

        state, _ = GmailSyncState.objects.get_or_create(
            connection_id=connection_id
        )

        if state.initial_sync_status not in (
            GmailSyncState.InitialSyncStatus.RECONCILING,
            GmailSyncState.InitialSyncStatus.COMPLETED,
        ):
            return None, "initial_sync_not_ready"

        updated = GmailSyncState.objects.filter(
            connection_id=connection_id,
            initial_sync_status__in=[
                GmailSyncState.InitialSyncStatus.RECONCILING,
                GmailSyncState.InitialSyncStatus.COMPLETED,
            ],
        ).filter(
            Q(sync_lock_token="")
            | Q(sync_lock_expires_at__isnull=True)
            | Q(sync_lock_expires_at__lte=now)
        ).update(
            sync_lock_token=token,
            sync_lock_expires_at=now + timedelta(
                seconds=cls.LOCK_TTL_SECONDS
            ),
        )

        if not updated:
            return None, "busy"

        return token, "acquired"

    @classmethod
    def _renew_lock(cls, connection_id, token):
        now = timezone.now()

        return GmailSyncState.objects.filter(
            connection_id=connection_id,
            sync_lock_token=token,
            sync_lock_expires_at__gt=now,
        ).update(
            sync_lock_expires_at=now + timedelta(
                seconds=cls.LOCK_TTL_SECONDS
            )
        ) == 1

    @classmethod
    def _release_with_error(cls, connection_id, token, error_message):
        now = timezone.now()

        GmailSyncState.objects.filter(
            connection_id=connection_id,
            sync_lock_token=token,
            sync_lock_expires_at__gt=now,
        ).update(
            sync_lock_token="",
            sync_lock_expires_at=None,
            last_error=error_message,
        )

    @classmethod
    def sync_page(cls, connection_id):
        """
        Process one Gmail History API page.

        The durable History cursor advances only after the final page succeeds.
        Reprocessing a page is safe because message storage is idempotent.
        """
        connection = GmailConnection.objects.filter(
            pk=connection_id,
            status=GmailConnection.Status.CONNECTED,
        ).first()

        if connection is None:
            return {"status": "connection_unavailable"}

        state = GmailSyncState.objects.filter(
            connection=connection
        ).first()

        if state is None or not state.last_history_id:
            return {"status": "missing_history_cursor"}

        token, lock_status = cls._acquire_lock(connection_id)

        if lock_status != "acquired":
            return {"status": lock_status}

        try:
            state.refresh_from_db()

            start_history_id = state.last_history_id
            page_token = state.history_page_token or None

            # Keep the cursor captured on the first page stable until
            # every page in this History batch has been processed.
            if page_token:
                if (
                    not isinstance(state.pending_history_id, str)
                    or not state.pending_history_id.isdigit()
                ):
                    raise ValidationError(
                        "The pending Gmail History cursor is invalid."
                    )
                target_history_id = state.pending_history_id
            else:
                target_history_id = ""

            if not cls._renew_lock(connection_id, token):
                return {"status": "lock_lost"}

            data = cls._request_history(
                connection,
                start_history_id,
                page_token,
            )

            response_history_id = data.get("historyId")

            if (
                not isinstance(response_history_id, str)
                or not response_history_id.isdigit()
            ):
                raise ValidationError(
                    "Gmail returned an invalid History cursor."
                )

            if not page_token:
                target_history_id = response_history_id

            changed_ids, deleted_ids = cls._extract_events(data)

            from gmail_integration.services.storage_service import (
                GmailMessageStorageService,
            )

            stored_count = 0
            deleted_count = 0

            for message_id in sorted(changed_ids):
                if not cls._renew_lock(connection_id, token):
                    return {"status": "lock_lost"}

                normalized = GmailMessageService.get_message(
                    connection,
                    message_id,
                )

                GmailMessageStorageService.save_message(
                    connection,
                    normalized,
                    history_id=normalized.get("history_id", ""),
                )
                stored_count += 1

            # Apply deletions after updates so deletion wins within this page.
            for message_id in sorted(deleted_ids):
                if not cls._renew_lock(connection_id, token):
                    return {"status": "lock_lost"}

                deleted, _ = GmailMessage.objects.filter(
                    connection=connection,
                    message_id=message_id,
                ).delete()

                if deleted:
                    deleted_count += 1

            next_page_token = data.get("nextPageToken", "")

            if next_page_token and (
                not isinstance(next_page_token, str)
                or len(next_page_token) > cls.MAX_PAGE_TOKEN_LENGTH
            ):
                raise ValidationError(
                    "Gmail returned an invalid next-page token."
                )

            if not cls._renew_lock(connection_id, token):
                return {"status": "lock_lost"}

            now = timezone.now()
            has_more_pages = bool(next_page_token)

            # Commit this page and release our lock in one conditional update.
            # If the lease expired or another worker took over, no checkpoint
            # is committed by this worker.
            update_fields = {
                "history_page_token": next_page_token or "",
                "pending_history_id": (
                    target_history_id if has_more_pages else ""
                ),
                "sync_lock_token": "",
                "sync_lock_expires_at": None,
                "last_error": "",
            }

            if not has_more_pages:
                update_fields.update({
                    "last_history_id": target_history_id,
                    "last_synced_at": now,
                })

                if (
                    state.initial_sync_status
                    == GmailSyncState.InitialSyncStatus.RECONCILING
                ):
                    update_fields["initial_sync_status"] = (
                        GmailSyncState.InitialSyncStatus.COMPLETED
                    )

                    if not state.initial_sync_completed_at:
                        update_fields["initial_sync_completed_at"] = now

            committed = GmailSyncState.objects.filter(
                connection_id=connection_id,
                sync_lock_token=token,
                sync_lock_expires_at__gt=now,
            ).update(**update_fields)

            if committed != 1:
                return {"status": "lock_lost"}

            return {
                "status": (
                    "more_pages"
                    if has_more_pages
                    else GmailSyncState.InitialSyncStatus.COMPLETED
                ),
                "stored_count": stored_count,
                "deleted_count": deleted_count,
                "next_page_available": has_more_pages,
                "history_id": (
                    target_history_id if not has_more_pages else None
                ),
            }

        except HistoryCursorExpired:
            now = timezone.now()

            GmailSyncState.objects.filter(
                connection_id=connection_id,
                sync_lock_token=token,
                sync_lock_expires_at__gt=now,
            ).update(
                history_page_token="",
                pending_history_id="",
                sync_lock_token="",
                sync_lock_expires_at=None,
                last_error=(
                    "Gmail history cursor expired; "
                    "full resynchronization is required."
                ),
            )

            return {"status": "history_cursor_expired"}

        except Exception as exc:
            logger.warning(
                "Gmail History sync failed for connection %s (%s).",
                connection_id,
                type(exc).__name__,
            )

            cls._release_with_error(
                connection_id,
                token,
                "History synchronization failed. Retry is required.",
            )

            return {"status": "error"}

