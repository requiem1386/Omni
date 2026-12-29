from unittest.mock import patch

from gmail_integration.models import GmailConnection
from gmail_integration.services.analysis_service import GmailAnalysisError
from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)
from gmail_integration.tasks import analyze_gmail_message
from gmail_integration.tests import GmailBaseTestCase


class GmailAnalysisTaskTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            google_account_id="analysis-task-account",
            email_address="analysis-task@example.com",
            refresh_token_encrypted="encrypted-refresh-token",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
            status=GmailConnection.Status.CONNECTED,
        )

        normalized_message = {
            "id": "task-message-001",
            "thread_id": "task-thread-001",
            "label_ids": ["INBOX"],
            "snippet": "Task test",
            "from": "sender@example.com",
            "to": "recipient@example.com",
            "cc": "",
            "subject": "Task analysis test",
            "message_id_header": "<task-001@example.com>",
            "text_body": "This is a test email.",
            "html_body": "",
            "plain_text": "This is a test email.",
            "is_unread": True,
        }

        self.message, _ = GmailMessageStorageService.save_message(
            self.connection,
            normalized_message,
        )

    @patch("gmail_integration.services.analysis_service.GmailAnalysisService")
    def test_task_analyzes_one_message(self, mock_service_class):
        mock_service = mock_service_class.return_value
        mock_service.analyze_message.return_value = {
            "category": "work",
            "importance": "high",
            "urgency": False,
            "needs_reply": True,
            "summary": "Test summary",
            "action_items": [],
            "confidence": 0.9,
        }

        result = analyze_gmail_message.run(
            str(self.connection.pk),
            self.message.message_id,
        )

        self.assertEqual(result["status"], "analyzed")
        self.assertEqual(result["category"], "work")
        self.assertEqual(result["importance"], "high")

        mock_service.analyze_message.assert_called_once_with(
            connection=self.connection,
            message_id=self.message.message_id,
        )

    @patch("gmail_integration.services.analysis_service.GmailAnalysisService")
    def test_task_rejects_disconnected_connection(self, mock_service_class):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        result = analyze_gmail_message.run(
            str(self.connection.pk),
            self.message.message_id,
        )

        self.assertEqual(result["status"], "connection_unavailable")
        mock_service_class.assert_not_called()

    @patch("gmail_integration.services.analysis_service.GmailAnalysisService")
    def test_task_rejects_unknown_message(self, mock_service_class):
        result = analyze_gmail_message.run(
            str(self.connection.pk),
            "unknown-message-id",
        )

        self.assertEqual(result["status"], "message_not_found")
        mock_service_class.assert_not_called()

    @patch("gmail_integration.services.analysis_service.GmailAnalysisService")
    def test_task_handles_analysis_error_safely(self, mock_service_class):
        mock_service = mock_service_class.return_value
        mock_service.analyze_message.side_effect = GmailAnalysisError(
            "Private internal error"
        )

        result = analyze_gmail_message.run(
            str(self.connection.pk),
            self.message.message_id,
        )

        self.assertEqual(result["status"], "analysis_failed")
        self.assertNotIn("Private internal error", str(result))
        self.assertNotIn("plain_text", result)
        self.assertNotIn("summary", result)
