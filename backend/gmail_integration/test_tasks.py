from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailSyncState,
)
from gmail_integration.tasks import (
    dispatch_gmail_syncs,
    start_gmail_sync,
    sync_gmail_history,
    sync_gmail_initial_page,
)
from gmail_integration.tests import GmailBaseTestCase


class GmailCeleryTaskTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            google_account_id="celery-test-account",
            email_address="celery-test@example.com",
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

    @patch("gmail_integration.tasks.sync_gmail_initial_page.apply_async")
    @patch("gmail_integration.tasks.GmailSyncService.sync_initial_page")
    def test_initial_page_queues_next_page_when_in_progress(
        self,
        mock_sync,
        mock_enqueue,
    ):
        mock_sync.return_value = {
            "status": GmailSyncState.InitialSyncStatus.IN_PROGRESS,
        }

        result = sync_gmail_initial_page.run(
            str(self.connection.pk)
        )

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.IN_PROGRESS,
        )

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
            countdown=2,
        )

    @patch("gmail_integration.tasks.sync_gmail_history.apply_async")
    @patch("gmail_integration.tasks.GmailSyncService.sync_initial_page")
    def test_initial_sync_queues_history_after_reconciling(
        self,
        mock_sync,
        mock_enqueue,
    ):
        mock_sync.return_value = {
            "status": GmailSyncState.InitialSyncStatus.RECONCILING,
        }

        result = sync_gmail_initial_page.run(
            str(self.connection.pk)
        )

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.RECONCILING,
        )

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
            countdown=2,
        )

    @patch("gmail_integration.tasks.sync_gmail_history.apply_async")
    @patch("gmail_integration.tasks.GmailHistoryService.sync_page")
    def test_history_task_queues_next_page(
        self,
        mock_sync,
        mock_enqueue,
    ):
        mock_sync.return_value = {
            "status": "more_pages",
        }

        result = sync_gmail_history.run(
            str(self.connection.pk)
        )

        self.assertEqual(result["status"], "more_pages")

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
            countdown=2,
        )

    @patch("gmail_integration.tasks.sync_gmail_history.apply_async")
    @patch("gmail_integration.tasks.GmailHistoryService.sync_page")
    def test_history_task_does_not_queue_when_completed(
        self,
        mock_sync,
        mock_enqueue,
    ):
        mock_sync.return_value = {
            "status": GmailSyncState.InitialSyncStatus.COMPLETED,
        }

        result = sync_gmail_history.run(
            str(self.connection.pk)
        )

        self.assertEqual(
            result["status"],
            GmailSyncState.InitialSyncStatus.COMPLETED,
        )

        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.sync_gmail_initial_page.apply_async")
    def test_start_sync_queues_initial_sync_for_pending_state(
        self,
        mock_enqueue,
    ):
        result = start_gmail_sync.run(
            str(self.connection.pk)
        )

        self.assertEqual(result["status"], "initial_sync_queued")

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
        )

    @patch("gmail_integration.tasks.sync_gmail_history.apply_async")
    def test_start_sync_queues_history_for_completed_state(
        self,
        mock_enqueue,
    ):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.COMPLETED
        )
        self.state.save(update_fields=["initial_sync_status"])

        result = start_gmail_sync.run(
            str(self.connection.pk)
        )

        self.assertEqual(result["status"], "history_sync_queued")

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
        )

    @patch("gmail_integration.tasks.sync_gmail_initial_page.apply_async")
    def test_start_sync_does_not_queue_for_disconnected_connection(
        self,
        mock_enqueue,
    ):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        result = start_gmail_sync.run(
            str(self.connection.pk)
        )

        self.assertEqual(result["status"], "connection_unavailable")
        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_queues_eligible_pending_connection(
        self,
        mock_enqueue,
    ):
        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["dispatched"], 1)

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
        )

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_skips_connection_with_active_lock(
        self,
        mock_enqueue,
    ):
        self.state.sync_lock_token = "active-lock-token"
        self.state.sync_lock_expires_at = (
            timezone.now() + timedelta(minutes=5)
        )
        self.state.save(
            update_fields=[
                "sync_lock_token",
                "sync_lock_expires_at",
            ]
        )

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 0)
        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_skips_connection_with_recorded_error(
        self,
        mock_enqueue,
    ):
        self.state.last_error = "Temporary Gmail API failure"
        self.state.save(update_fields=["last_error"])

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 0)
        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_skips_revoked_connection(
        self,
        mock_enqueue,
    ):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 0)
        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_queues_stale_completed_connection(
        self,
        mock_enqueue,
    ):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.COMPLETED
        )
        self.state.last_synced_at = (
            timezone.now() - timedelta(minutes=5)
        )
        self.state.save(
            update_fields=[
                "initial_sync_status",
                "last_synced_at",
            ]
        )

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 1)

        mock_enqueue.assert_called_once_with(
            args=[str(self.connection.pk)],
        )

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_skips_recently_synced_completed_connection(
        self,
        mock_enqueue,
    ):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.COMPLETED
        )
        self.state.last_synced_at = timezone.now()
        self.state.save(
            update_fields=[
                "initial_sync_status",
                "last_synced_at",
            ]
        )

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 0)
        mock_enqueue.assert_not_called()

    @patch("gmail_integration.tasks.start_gmail_sync.apply_async")
    def test_dispatcher_skips_failed_initial_sync(
        self,
        mock_enqueue,
    ):
        self.state.initial_sync_status = (
            GmailSyncState.InitialSyncStatus.FAILED
        )
        self.state.save(update_fields=["initial_sync_status"])

        result = dispatch_gmail_syncs.run()

        self.assertEqual(result["dispatched"], 0)
        mock_enqueue.assert_not_called()
