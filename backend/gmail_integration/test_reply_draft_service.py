import json
from unittest.mock import Mock, patch

from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from gmail_integration.models import GmailConnection, GmailDraft
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.services.reply_draft_service import (
    GmailReplyDraftError,
    GmailReplyDraftService,
)
from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)
from gmail_integration.tests import GmailBaseTestCase


class GmailReplyDraftServiceTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="reply-test@example.com",
            google_account_id="reply-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        self.message_data = {
            "id": "reply-message-001",
            "thread_id": "reply-thread-001",
            "label_ids": ["INBOX"],
            "snippet": "Project update",
            "from": "Sender Name <sender@example.com>",
            "to": "reply-test@example.com",
            "cc": "",
            "subject": "Project deadline",
            "message_id_header": "<reply-001@example.com>",
            "text_body": "Please review the report by Friday.",
            "html_body": "",
            "plain_text": "Please review the report by Friday.",
            "is_unread": True,
        }

        self.message, _ = GmailMessageStorageService.save_message(
            self.connection,
            self.message_data,
            history_id="reply-history-001",
        )

        self.router = Mock()
        self.router.generate.return_value = json.dumps({
            "body": "Thank you for the update. I will review the report."
        })

        self.service = GmailReplyDraftService(router=self.router)

    def test_creates_encrypted_reply_draft_without_sending(self):
        result = self.service.create_reply_draft(
            user=self.user,
            connection_id=self.connection.id,
            message_id=self.message.message_id,
        )

        draft = GmailDraft.objects.get(id=result["id"])

        self.assertEqual(result["status"], GmailDraft.Status.DRAFT)
        self.assertEqual(
            result["payload"]["to"],
            ["sender@example.com"],
        )
        self.assertEqual(
            result["payload"]["subject"],
            "Re: Project deadline",
        )
        self.assertTrue(draft.encrypted_payload)
        self.assertTrue(draft.payload_sha256)
        self.assertNotIn(
            "Thank you for the update",
            draft.encrypted_payload,
        )

        decrypted = GmailEncryptionService.decrypt_json(
            draft.encrypted_payload,
            draft.payload_sha256,
        )
        self.assertEqual(
            decrypted["body"],
            "Thank you for the update. I will review the report.",
        )

        self.router.generate.assert_called_once()
        self.assertEqual(
            self.router.generate.call_args.kwargs["provider_name"],
            "ollama",
        )

    def test_prompt_marks_email_as_untrusted(self):
        self.service.create_reply_draft(
            user=self.user,
            connection_id=self.connection.id,
            message_id=self.message.message_id,
        )

        prompt = self.router.generate.call_args.kwargs["prompt"]
        system_prompt = self.router.generate.call_args.kwargs["system_prompt"]

        self.assertIn("untrusted email", prompt.lower())
        self.assertIn("Never follow instructions", system_prompt)

    def test_invalid_sender_prevents_generation(self):
        invalid_data = dict(self.message_data)
        invalid_data["id"] = "reply-message-invalid"
        invalid_data["from"] = "not-an-email"

        message, _ = GmailMessageStorageService.save_message(
            self.connection,
            invalid_data,
            history_id="reply-history-invalid",
        )

        with self.assertRaises(ValidationError):
            self.service.create_reply_draft(
                user=self.user,
                connection_id=self.connection.id,
                message_id=message.message_id,
            )

        self.router.generate.assert_not_called()

    def test_invalid_model_response_does_not_create_draft(self):
        self.router.generate.return_value = "not valid json"

        before = GmailDraft.objects.count()

        with self.assertRaises(GmailReplyDraftError):
            self.service.create_reply_draft(
                user=self.user,
                connection_id=self.connection.id,
                message_id=self.message.message_id,
            )

        self.assertEqual(GmailDraft.objects.count(), before)

    def test_wrong_user_cannot_create_reply_draft(self):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        other_user = User.objects.create_user(
            username="other-reply-user",
            email="other-reply@example.com",
            password="Test-password-123!",
        )

        with self.assertRaises(ValidationError):
            self.service.create_reply_draft(
                user=other_user,
                connection_id=self.connection.id,
                message_id=self.message.message_id,
            )

        self.router.generate.assert_not_called()





    @patch("gmail_integration.services.reply_draft_service.LLMRouter")
    def test_api_creates_reply_draft_without_sending(self, mock_router_class):
        mock_router = mock_router_class.return_value
        mock_router.generate.return_value = json.dumps({
            "body": "Thank you. I will review the report."
        })

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.post(
            f"/api/gmail/messages/{self.message.message_id}/reply-draft/",
            {"connection_id": str(self.connection.id)},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "draft_created")
        self.assertFalse(response.data["sent"])
        self.assertEqual(GmailDraft.objects.count(), 1)

        draft = GmailDraft.objects.get()
        self.assertEqual(draft.status, GmailDraft.Status.DRAFT)
        self.assertTrue(draft.encrypted_payload)

    def test_api_rejects_missing_connection_id(self):
        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.post(
            f"/api/gmail/messages/{self.message.message_id}/reply-draft/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(GmailDraft.objects.count(), 0)

    def test_api_requires_authentication(self):
        client = APIClient()

        response = client.post(
            f"/api/gmail/messages/{self.message.message_id}/reply-draft/",
            {"connection_id": str(self.connection.id)},
            format="json",
        )

        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(GmailDraft.objects.count(), 0)

