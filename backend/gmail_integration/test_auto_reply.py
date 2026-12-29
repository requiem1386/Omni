from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from gmail_integration.models import (
    GmailAutoReply,
    GmailConnection,
)
from gmail_integration.services.auto_reply_service import (
    GmailAutoReplyService,
)
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.services.storage_service import GmailMessageStorageService


User = get_user_model()


@override_settings(GMAIL_TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"))
class GmailAutoReplyServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="auto-reply-user",
            email="owner@example.com",
            password="test-password-123",
        )
        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="owner@example.com",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.send",
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
            status=GmailConnection.Status.CONNECTED,
        )
        self.source, _ = GmailMessageStorageService.save_message(
            self.connection,
            {
                "id": "gmail-message-1",
                "label_ids": [],
                "snippet": "Project update request",
                "cc": "",
                "text_body": "Could you send me the project update?",
                "html_body": "",
                "is_unread": True,
                "thread_id": "gmail-thread-1",
                "from": "Customer <customer@example.com>",
                "to": "owner@example.com",
                "subject": "Project update",
                "date": "2026-12-11T09:00:00Z",
                "message_id_header": "<customer-1@example.com>",
                "references": "",
                "plain_text": "Could you send me the project update?",
                "date": timezone.now(),
            },
        )
        self.router = Mock()
        self.service = GmailAutoReplyService(router=self.router)

    def test_rejects_connection_owned_by_another_user(self):
        other_user = User.objects.create_user(
            username="another-user",
            email="another@example.com",
            password="test-password-123",
        )

        with self.assertRaises(ValidationError):
            self.service.execute(
                user=other_user,
                connection_id=self.connection.pk,
                message_id=self.source.message_id,
            )

        self.assertFalse(GmailAutoReply.objects.exists())

    def test_rejects_connection_without_send_scope(self):
        self.connection.granted_scopes = [
            "https://www.googleapis.com/auth/gmail.readonly"
        ]
        self.connection.save(update_fields=["granted_scopes"])

        with self.assertRaises(ValidationError):
            self.service.execute(
                user=self.user,
                connection_id=self.connection.pk,
                message_id=self.source.message_id,
            )

        self.assertFalse(GmailAutoReply.objects.exists())

    @patch(
        "gmail_integration.services.auto_reply_service.GmailTokenService.refresh_access_token",
        return_value="access-token",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._fetch_thread",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._send",
        return_value="sent-message-1",
    )
    def test_sends_reply_and_persists_encrypted_reply(
        self,
        send_mock,
        thread_mock,
        token_mock,
    ):
        thread_mock.return_value = [
            {
                "from": "customer@example.com",
                "to": "owner@example.com",
                "subject": "Project update",
                "date": "2026-12-11T09:00:00Z",
                "message_id": "<customer-1@example.com>",
                "body": "Could you send me the project update?",
            }
        ]
        self.router.generate.return_value = (
            '{"reply_needed": true, "body": "The project is on track."}'
        )

        result = self.service.execute(
            user=self.user,
            connection_id=self.connection.pk,
            message_id=self.source.message_id,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "sent")
        self.assertEqual(result["reply"], "The project is on track.")
        send_mock.assert_called_once()
        self.assertEqual(
            self.router.generate.call_args.kwargs["provider_name"],
            "cloudflare",
        )

        record = GmailAutoReply.objects.get(source_message=self.source)
        self.assertEqual(record.status, GmailAutoReply.Status.SENT)
        self.assertNotIn("The project is on track.", record.encrypted_reply)

        decrypted = GmailEncryptionService.decrypt_json(
            record.encrypted_reply,
            record.reply_sha256,
        )
        self.assertEqual(decrypted["body"], "The project is on track.")

    @patch(
        "gmail_integration.services.auto_reply_service.GmailTokenService.refresh_access_token",
        return_value="access-token",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._fetch_thread",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._send",
    )
    def test_does_not_send_when_reply_is_not_needed(
        self,
        send_mock,
        thread_mock,
        token_mock,
    ):
        thread_mock.return_value = [
            {
                "from": "customer@example.com",
                "to": "owner@example.com",
                "subject": "Thank you",
                "date": "2026-12-11T09:00:00Z",
                "message_id": "<customer-1@example.com>",
                "body": "Thanks, that answers my question.",
            }
        ]
        self.router.generate.return_value = (
            '{"reply_needed": false, "body": ""}'
        )

        result = self.service.execute(
            user=self.user,
            connection_id=self.connection.pk,
            message_id=self.source.message_id,
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "no_reply")
        send_mock.assert_not_called()

        record = GmailAutoReply.objects.get(source_message=self.source)
        self.assertEqual(record.status, GmailAutoReply.Status.NO_REPLY)

    @patch(
        "gmail_integration.services.auto_reply_service.GmailTokenService.refresh_access_token",
        return_value="access-token",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._fetch_thread",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._send",
    )
    def test_blocks_reply_that_copies_source_email(
        self,
        send_mock,
        thread_mock,
        token_mock,
    ):
        thread_mock.return_value = [
            {
                "from": "customer@example.com",
                "to": "owner@example.com",
                "subject": "Project update",
                "date": "2026-12-11T09:00:00Z",
                "message_id": "<customer-1@example.com>",
                "body": "Could you send me the project update?",
            }
        ]
        self.router.generate.return_value = (
            '{"reply_needed": true, '
            '"body": "Could you send me the project update?"}'
        )

        with self.assertRaises(ValidationError):
            self.service.execute(
                user=self.user,
                connection_id=self.connection.pk,
                message_id=self.source.message_id,
            )

        send_mock.assert_not_called()
        self.router.generate.assert_called_once()
        self.assertEqual(
            self.router.generate.call_args.kwargs["provider_name"],
            "cloudflare",
        )

        record = GmailAutoReply.objects.get(source_message=self.source)
        self.assertEqual(record.status, GmailAutoReply.Status.FAILED)

    @patch(
        "gmail_integration.services.auto_reply_service.GmailTokenService.refresh_access_token",
        return_value="access-token",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._fetch_thread",
    )
    @patch(
        "gmail_integration.services.auto_reply_service.GmailAutoReplyService._send",
        return_value="sent-message-1",
    )
    def test_second_request_does_not_send_duplicate(
        self,
        send_mock,
        thread_mock,
        token_mock,
    ):
        thread_mock.return_value = [
            {
                "from": "customer@example.com",
                "to": "owner@example.com",
                "subject": "Project update",
                "date": "2026-12-11T09:00:00Z",
                "message_id": "<customer-1@example.com>",
                "body": "Could you send me the project update?",
            }
        ]
        self.router.generate.return_value = (
            '{"reply_needed": true, "body": "The project is on track."}'
        )

        first = self.service.execute(
            user=self.user,
            connection_id=self.connection.pk,
            message_id=self.source.message_id,
        )
        second = self.service.execute(
            user=self.user,
            connection_id=self.connection.pk,
            message_id=self.source.message_id,
        )

        self.assertEqual(first["status"], "sent")
        self.assertEqual(second["status"], "sent")
        self.assertEqual(second["reply"], "The project is on track.")
        send_mock.assert_called_once()
        self.router.generate.assert_called_once()



