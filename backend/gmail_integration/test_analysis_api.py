from django.utils import timezone
from rest_framework.test import APIClient

from gmail_integration.models import GmailConnection, GmailMessage
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.services.storage_service import GmailMessageStorageService
from gmail_integration.tests import GmailBaseTestCase


class GmailMessageAnalysisAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="analysis-api@example.com",
            google_account_id="analysis-api-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        self.message_id = "analysis-api-message-001"

        GmailMessageStorageService.save_message(
            self.connection,
            {
                "id": self.message_id,
                "thread_id": "analysis-api-thread-001",
                "label_ids": ["INBOX"],
                "snippet": "Analysis test email",
                "from": "sender@example.com",
                "to": "analysis-api@example.com",
                "cc": "",
                "subject": "Project update",
                "message_id_header": "<analysis-api@example.com>",
                "text_body": "The project is ready for review.",
                "html_body": "",
                "plain_text": "The project is ready for review.",
                "is_unread": True,
                "date": timezone.now(),
            },
        )

        self.message = GmailMessage.objects.get(
            connection=self.connection,
            message_id=self.message_id,
        )

        self.url = (
            f"/api/gmail/messages/{self.message_id}/analysis/"
            f"?connection_id={self.connection.id}"
        )

        self.analysis = {
            "category": "work",
            "importance": "high",
            "urgency": False,
            "needs_reply": True,
            "summary": "The project is ready for review.",
            "action_items": [
                {
                    "title": "Review the project",
                    "due_date": None,
                }
            ],
            "confidence": 0.95,
        }

    def mark_as_analyzed(self):
        encrypted, digest = GmailEncryptionService.encrypt_json(
            self.analysis
        )

        self.message.analysis_payload_encrypted = encrypted
        self.message.analysis_sha256 = digest
        self.message.processing_status = (
            GmailMessage.ProcessingStatus.ANALYZED
        )
        self.message.analyzed_at = timezone.now()
        self.message.save()

    def test_owner_can_read_decrypted_analysis(self):
        self.mark_as_analyzed()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(response.data["status"], "analyzed")
        self.assertEqual(response.data["analysis"], self.analysis)

        self.assertNotIn(
            "analysis_payload_encrypted",
            response.data,
        )
        self.assertNotIn("analysis_sha256", response.data)

    def test_another_user_cannot_read_analysis(self):
        self.mark_as_analyzed()

        another_user = type(self.user).objects.create_user(
            username="analysis-api-other",
            email="analysis-api-other@example.com",
            password="TestPassword123!",
        )

        other_client = APIClient()
        other_client.force_authenticate(user=another_user)

        response = other_client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_pending_analysis_returns_status_without_payload(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")
        self.assertIsNone(response.data["analysis"])

    def test_failed_analysis_returns_safe_error(self):
        self.message.processing_status = (
            GmailMessage.ProcessingStatus.FAILED
        )
        self.message.processing_error = (
            "Email analysis failed. Please retry."
        )
        self.message.save()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "failed")
        self.assertIsNone(response.data["analysis"])
        self.assertEqual(
            response.data["detail"],
            "Email analysis failed. Please retry.",
        )

    def test_missing_connection_id_returns_400(self):
        response = self.client.get(
            f"/api/gmail/messages/{self.message_id}/analysis/"
        )

        self.assertEqual(response.status_code, 400)

    def test_unknown_message_returns_404(self):
        response = self.client.get(
            f"/api/gmail/messages/unknown-message/analysis/"
            f"?connection_id={self.connection.id}"
        )

        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_user_cannot_read_analysis(self):
        client = APIClient()

        response = client.get(self.url)

        self.assertEqual(response.status_code, 401)
