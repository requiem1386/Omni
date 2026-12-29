from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from gmail_integration.models import (
    GmailSyncState,
)
from gmail_integration.services.sync_service import (
    GmailSyncService,
)
from gmail_integration.tests import GmailBaseTestCase


class GmailSyncLockLeaseTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        from gmail_integration.models import GmailConnection

        self.connection = GmailConnection.objects.create(
            user=self.user,
            google_account_id="lease-test-account",
            email_address="lease-test@example.com",
            refresh_token_encrypted="encrypted-refresh-token",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            status=GmailConnection.Status.CONNECTED,
        )

        self.state = GmailSyncState.objects.create(
            connection=self.connection,
            last_history_id="123456789",
        )

    def test_worker_can_renew_its_active_lock(self):
        token, status = GmailSyncService._acquire_lock(
            self.connection.pk
        )

        self.assertEqual(status, "acquired")

        # Simulate a worker renewing its lease near expiration.
        self.state.sync_lock_expires_at = (
            timezone.now() + timedelta(seconds=10)
        )
        self.state.save(update_fields=["sync_lock_expires_at"])

        self.state.refresh_from_db()
        original_expiry = self.state.sync_lock_expires_at

        renewed = GmailSyncService._renew_lock(
            self.connection.pk,
            token,
        )

        self.assertTrue(renewed)

        self.state.refresh_from_db()

        self.assertGreater(
            self.state.sync_lock_expires_at,
            original_expiry,
        )
        self.assertEqual(self.state.sync_lock_token, token)

    def test_expired_lock_cannot_be_renewed(self):
        self.state.sync_lock_token = "expired-worker-token"
        self.state.sync_lock_expires_at = (
            timezone.now() - timedelta(seconds=10)
        )
        self.state.save(
            update_fields=[
                "sync_lock_token",
                "sync_lock_expires_at",
            ]
        )

        renewed = GmailSyncService._renew_lock(
            self.connection.pk,
            "expired-worker-token",
        )

        self.assertFalse(renewed)

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.sync_lock_token,
            "expired-worker-token",
        )

    def test_expired_worker_cannot_release_or_change_checkpoint(self):
        self.state.sync_lock_token = "expired-worker-token"
        self.state.sync_lock_expires_at = (
            timezone.now() - timedelta(seconds=10)
        )
        self.state.next_page_token = "keep-this-checkpoint"
        self.state.save(
            update_fields=[
                "sync_lock_token",
                "sync_lock_expires_at",
                "next_page_token",
            ]
        )

        released = GmailSyncService._release_lock(
            self.connection.pk,
            "expired-worker-token",
            status=GmailSyncState.InitialSyncStatus.FAILED,
            error="stale worker",
            next_page_token="must-not-be-saved",
        )

        self.assertEqual(released, 0)

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.sync_lock_token,
            "expired-worker-token",
        )
        self.assertEqual(
            self.state.next_page_token,
            "keep-this-checkpoint",
        )
        self.assertEqual(
            self.state.initial_sync_status,
            GmailSyncState.InitialSyncStatus.PENDING,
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
    def test_worker_stops_when_another_worker_takes_its_lock(
        self,
        mock_list,
        mock_get,
        mock_save,
    ):
        mock_list.return_value = {
            "messages": [
                {"id": "lease-message-001"},
                {"id": "lease-message-002"},
            ],
            "next_page_token": "next-page",
            "result_size_estimate": 2,
        }

        mock_get.side_effect = [
            {
                "id": "lease-message-001",
                "history_id": "123456790",
            },
            {
                "id": "lease-message-002",
                "history_id": "123456791",
            },
        ]

        def take_lock_from_another_worker(*args, **kwargs):
            GmailSyncState.objects.filter(
                connection=self.connection
            ).update(
                sync_lock_token="new-worker-token",
                sync_lock_expires_at=(
                    timezone.now() + timedelta(minutes=5)
                ),
            )
            return {
                "id": "lease-message-001",
                "history_id": "123456790",
            }

        mock_get.side_effect = take_lock_from_another_worker

        result = GmailSyncService.sync_initial_page(
            self.connection.pk
        )

        self.assertEqual(result["status"], "lock_lost")
        self.assertEqual(result["stored_count"], 1)

        mock_get.assert_called_once()
        mock_save.assert_called_once()

        self.state.refresh_from_db()

        self.assertEqual(
            self.state.sync_lock_token,
            "new-worker-token",
        )
        self.assertEqual(self.state.next_page_token, "")
        self.assertEqual(
            self.state.last_history_id,
            "123456789",
        )
