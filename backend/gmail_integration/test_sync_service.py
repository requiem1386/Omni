from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailSyncState,
)
from gmail_integration.services.sync_service import GmailSyncService
from gmail_integration.tests import GmailBaseTestCase


class GmailSyncServiceTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            google_account_id="sync-test-account",
            email_address="sync-test@example.com",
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
        )

    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageStorageService.save_message"
    )
    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.get_message"
    )
    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.list_messages"
    )
    def test_initial_page_saves_messages_and_persists_next_page(
        self,
        mock_list,
        mock_get,
        mock_save,
    ):
        mock_list.return_value = {
            "messages": [
                {"id": "message-001"},
                {"id": "message-002"},
            ],
            "next_page_token": "next-page-token",
            "result_size_estimate": 150,
        }

        mock_get.side_effect = [
            {
                "id": "message-001",
                "history_id": "987654322",
            },
            {
                "id": "message-002",
                "history_id": "987654323",
            },
        ]

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.IN_PROGRESS,
        )
        self.assertEqual(result["stored_count"], 2)
        self.assertTrue(result["next_page_available"])
        self.assertEqual(result["result_size_estimate"], 150)

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.next_page_token,
            "next-page-token",
        )
        self.assertEqual(
            self.state.last_history_id,
            "987654321",
        )
        self.assertEqual(self.state.sync_lock_token, "")
        self.assertIsNone(self.state.sync_lock_expires_at)

        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(mock_save.call_count, 2)

    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageStorageService.save_message"
    )
    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.get_message"
    )
    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.list_messages"
    )
    def test_last_page_moves_to_reconciling_without_advancing_history(
        self,
        mock_list,
        mock_get,
        mock_save,
    ):
        self.state.next_page_token = "previous-page-token"
        self.state.save(update_fields=["next_page_token"])

        mock_list.return_value = {
            "messages": [
                {"id": "message-final"},
            ],
            "next_page_token": None,
            "result_size_estimate": 1,
        }

        mock_get.return_value = {
            "id": "message-final",
            "history_id": "987654399",
        }

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.RECONCILING,
        )
        self.assertEqual(result["stored_count"], 1)
        self.assertFalse(result["next_page_available"])

        self.state.refresh_from_db()

        self.assertEqual(self.state.next_page_token, "")
        self.assertEqual(
            self.state.initial_sync_status,
            GmailSyncState.InitialSyncStatus.RECONCILING,
        )
        self.assertEqual(
            self.state.last_history_id,
            "987654321",
        )
        self.assertIsNone(self.state.initial_sync_completed_at)

        mock_list.assert_called_once()
        self.assertEqual(
            mock_list.call_args.kwargs["page_token"],
            "previous-page-token",
        )

    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.list_messages"
    )
    def test_active_lock_prevents_concurrent_sync(
        self,
        mock_list,
    ):
        self.state.sync_lock_token = "another-worker-token"
        self.state.sync_lock_expires_at = (
            timezone.now() + timedelta(minutes=5)
        )
        self.state.save(
            update_fields=[
                "sync_lock_token",
                "sync_lock_expires_at",
            ]
        )

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(result["status"], "locked")
        mock_list.assert_not_called()

    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.list_messages"
    )
    def test_completed_sync_is_not_started_again(
        self,
        mock_list,
    ):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.COMPLETED
        )
        self.state.save(update_fields=["initial_sync_status"])

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(result["status"], "completed")
        mock_list.assert_not_called()

    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.get_message"
    )
    @patch(
        "gmail_integration.services.sync_service."
        "GmailMessageService.list_messages"
    )
    def test_failure_releases_lock_and_preserves_page_checkpoint(
        self,
        mock_list,
        mock_get,
    ):
        self.state.next_page_token = "retry-this-page"
        self.state.save(update_fields=["next_page_token"])

        mock_list.return_value = {
            "messages": [{"id": "message-error"}],
            "next_page_token": None,
            "result_size_estimate": 1,
        }
        mock_get.side_effect = RuntimeError(
            "Simulated Gmail API failure"
        )

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(result["status"], "error")
        self.assertEqual(
            result["error_type"],
            "RuntimeError",
        )

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.initial_sync_status,
            GmailSyncState.InitialSyncStatus.FAILED,
        )
        self.assertEqual(
            self.state.next_page_token,
            "retry-this-page",
        )
        self.assertEqual(self.state.sync_lock_token, "")
        self.assertIsNone(self.state.sync_lock_expires_at)
        self.assertIn("RuntimeError", self.state.last_error)

    def test_missing_history_cursor_fails_safely(self):
        self.state.last_history_id = ""
        self.state.save(update_fields=["last_history_id"])

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_type"], "ValueError")

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.initial_sync_status,
            GmailSyncState.InitialSyncStatus.FAILED,
        )
        self.assertEqual(self.state.sync_lock_token, "")
