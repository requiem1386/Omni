from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailSyncState,
)
from gmail_integration.services.history_service import (
    GmailHistoryService,
    HistoryCursorExpired,
)
from gmail_integration.tests import GmailBaseTestCase


class GmailHistoryServiceTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            google_account_id="history-test-account",
            email_address="history-test@example.com",
            refresh_token_encrypted="encrypted-refresh-token",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            status=GmailConnection.Status.CONNECTED,
        )

        self.state = GmailSyncState.objects.create(
            connection=self.connection,
            last_history_id="987654321",
            initial_sync_status=(
                GmailSyncState.InitialSyncStatus.RECONCILING
            ),
        )

    @patch(
        "gmail_integration.services.storage_service."
        "GmailMessageStorageService.save_message"
    )
    @patch(
        "gmail_integration.services.history_service."
        "GmailMessageService.get_message"
    )
    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history"
    )
    def test_first_page_persists_pending_cursor_without_advancing_main_cursor(
        self,
        mock_request,
        mock_get,
        mock_save,
    ):
        mock_request.return_value = {
            "historyId": "987654330",
            "nextPageToken": "history-next-page",
            "history": [
                {
                    "id": "987654325",
                    "messagesAdded": [
                        {"message": {"id": "message-001"}}
                    ],
                }
            ],
        }

        mock_get.return_value = {
            "id": "message-001",
            "history_id": "987654326",
        }

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(result["status"], "more_pages")
        self.assertEqual(result["stored_count"], 1)
        self.assertTrue(result["next_page_available"])

        self.state.refresh_from_db()

        self.assertEqual(self.state.last_history_id, "987654321")
        self.assertEqual(
            self.state.pending_history_id,
            "987654330",
        )
        self.assertEqual(
            self.state.history_page_token,
            "history-next-page",
        )
        self.assertEqual(self.state.sync_lock_token, "")
        self.assertEqual(mock_save.call_count, 1)

    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history"
    )
    def test_final_page_commits_original_pending_cursor(self, mock_request):
        self.state.history_page_token = "history-next-page"
        self.state.pending_history_id = "987654330"
        self.state.save(
            update_fields=[
                "history_page_token",
                "pending_history_id",
            ]
        )

        mock_request.return_value = {
            # A later response cursor must not replace the first page target.
            "historyId": "987654340",
            "history": [],
        }

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.COMPLETED,
        )
        self.assertEqual(result["history_id"], "987654330")

        mock_request.assert_called_once_with(
            self.connection,
            "987654321",
            "history-next-page",
        )

        self.state.refresh_from_db()

        self.assertEqual(self.state.last_history_id, "987654330")
        self.assertEqual(self.state.pending_history_id, "")
        self.assertEqual(self.state.history_page_token, "")
        self.assertEqual(
            self.state.initial_sync_status,
            GmailSyncState.InitialSyncStatus.COMPLETED,
        )
        self.assertIsNotNone(self.state.last_synced_at)

    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history"
    )
    def test_empty_final_page_advances_cursor(self, mock_request):
        mock_request.return_value = {
            "historyId": "987654400",
            "history": [],
        }

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.COMPLETED,
        )

        self.state.refresh_from_db()
        self.assertEqual(self.state.last_history_id, "987654400")

    def test_deleted_message_takes_precedence_over_changed_message(self):
        changed, deleted = GmailHistoryService._extract_events({
            "history": [
                {
                    "messagesAdded": [
                        {"message": {"id": "message-001"}}
                    ],
                    "messagesDeleted": [
                        {"message": {"id": "message-001"}}
                    ],
                    "labelsAdded": [
                        {"message": {"id": "message-002"}}
                    ],
                }
            ]
        })

        self.assertEqual(changed, {"message-002"})
        self.assertEqual(deleted, {"message-001"})

    def test_invalid_history_event_is_rejected(self):
        with self.assertRaises(ValidationError):
            GmailHistoryService._extract_events({
                "history": [
                    {
                        "messagesAdded": [
                            {"message": {"id": "../invalid"}}
                        ]
                    }
                ]
            })

    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history",
        side_effect=HistoryCursorExpired(),
    )
    def test_expired_cursor_is_reported_without_advancing(self, mock_request):
        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(
            result["status"],
            "history_cursor_expired",
        )

        self.state.refresh_from_db()

        self.assertEqual(self.state.last_history_id, "987654321")
        self.assertEqual(self.state.history_page_token, "")
        self.assertEqual(self.state.pending_history_id, "")
        self.assertIn("expired", self.state.last_error.lower())
        self.assertEqual(self.state.sync_lock_token, "")

    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history",
        side_effect=ValidationError("Temporary failure"),
    )
    def test_failure_preserves_existing_page_checkpoint(self, mock_request):
        self.state.history_page_token = "retry-this-page"
        self.state.pending_history_id = "987654330"
        self.state.save(
            update_fields=[
                "history_page_token",
                "pending_history_id",
            ]
        )

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(result["status"], "error")

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.history_page_token,
            "retry-this-page",
        )
        self.assertEqual(
            self.state.pending_history_id,
            "987654330",
        )
        self.assertEqual(self.state.last_history_id, "987654321")
        self.assertEqual(self.state.sync_lock_token, "")

    def test_active_lock_prevents_concurrent_history_sync(self):
        self.state.sync_lock_token = "another-worker"
        self.state.sync_lock_expires_at = (
            timezone.now() + timedelta(minutes=5)
        )
        self.state.save(
            update_fields=[
                "sync_lock_token",
                "sync_lock_expires_at",
            ]
        )

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(result["status"], "busy")

    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._request_history"
    )
    @patch(
        "gmail_integration.services.history_service."
        "GmailHistoryService._renew_lock",
        return_value=False,
    )
    def test_lost_lock_stops_before_history_request(
        self,
        mock_renew,
        mock_request,
    ):
        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(result["status"], "lock_lost")
        mock_request.assert_not_called()

    def test_history_sync_requires_initial_reconciliation(self):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.IN_PROGRESS
        )
        self.state.save(update_fields=["initial_sync_status"])

        result = GmailHistoryService.sync_page(self.connection.pk)

        self.assertEqual(result["status"], "initial_sync_not_ready")
