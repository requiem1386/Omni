import base64
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from unittest.mock import Mock, patch

import requests

from django.utils import timezone
from rest_framework.test import APIClient

from gmail_integration.models import GmailConnection, GmailDraft
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.services.send_service import GmailSendService
from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)
from gmail_integration.tests import GmailBaseTestCase

from toolkit.models import (
    Tool,
    ToolPermission,
    ToolExecutionConfirmation,
    ToolExecutionLog,
)
from toolkit.services.gmail_tools import register_gmail_tools


class GmailDraftSendAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="send-test@example.com",
            google_account_id="send-test-account",
            status=GmailConnection.Status.CONNECTED,
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                GmailSendService.SEND_SCOPE,
            ],
        )

        self.payload = {
            "to": ["recipient@example.com"],
            "cc": [],
            "bcc": [],
            "subject": "Private test subject",
            "body": "PRIVATE_EMAIL_BODY_9382",
        }

        GmailMessageStorageService.save_message(
            self.connection,
            {
                "id": "source-message-001",
                "thread_id": "thread-001",
                "label_ids": ["INBOX"],
                "snippet": "Original message",
                "from": "sender@example.com",
                "to": "send-test@example.com",
                "cc": "",
                "subject": "Private test subject",
                "message_id_header": "<original-001@example.com>",
                "references": "<older-001@example.com>",
                "text_body": "Original body",
                "html_body": "",
                "plain_text": "Original body",
                "is_unread": True,
            },
            history_id="send-history-001",
        )

        encrypted, digest = GmailEncryptionService.encrypt_json(
            self.payload
        )

        self.draft = GmailDraft.objects.create(
            user=self.user,
            connection=self.connection,
            source_message_id="source-message-001",
            thread_id="thread-001",
            encrypted_payload=encrypted,
            payload_sha256=digest,
            status=GmailDraft.Status.DRAFT,
            expires_at=timezone.now() + timedelta(hours=24),
        )

        register_gmail_tools()

        self.tool = Tool.objects.get(name="gmail.send_draft")

        self.request_url = (
            f"/api/gmail/drafts/{self.draft.id}/send/request/"
        )
        self.execute_url = (
            f"/api/gmail/drafts/{self.draft.id}/send/execute/"
        )

        self.decision_url = "/api/tools/confirmations/{}/decision/"

    def grant_send_permission(self):
        ToolPermission.objects.update_or_create(
            user=self.user,
            tool=self.tool,
            defaults={
                "permission": ToolPermission.PermissionLevel.ALLOWED,
            },
        )

    def request_confirmation(self):
        response = self.client.post(
            self.request_url,
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 202)
        self.assertNotIn("confirmation_token", response.data)
        return response.data["confirmation_id"]

    def approve_confirmation(self, confirmation_id):
        return self.client.post(
            self.decision_url.format(confirmation_id),
            {"decision": "approve"},
            format="json",
        )

    def execute_confirmation(self, confirmation_id):
        return self.client.post(
            self.execute_url,
            {"confirmation_id": confirmation_id},
            format="json",
        )

    def test_send_permission_is_denied_by_default(self):
        response = self.client.post(
            self.request_url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.DRAFT,
        )

        self.assertFalse(
            ToolExecutionConfirmation.objects.filter(
                user=self.user,
                tool=self.tool,
            ).exists()
        )

    def test_rejected_confirmation_releases_draft(self):
        self.grant_send_permission()

        confirmation_id = self.request_confirmation()

        response = self.client.post(
            self.decision_url.format(confirmation_id),
            {"decision": "reject"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.DRAFT,
        )

        confirmation = ToolExecutionConfirmation.objects.get(
            id=confirmation_id
        )
        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.REJECTED,
        )

    @patch(
        "gmail_integration.services.send_service.requests.post"
    )
    @patch.object(
        GmailSendService,
        "send_draft",
        wraps=GmailSendService.send_draft,
    )
    @patch(
        "gmail_integration.services.send_service.GmailTokenService.refresh_access_token",
        return_value="fake-access-token",
    )
    def test_approved_confirmation_sends_once(
        self,
        mock_refresh,
        mock_send,
        mock_post,
    ):
        self.grant_send_permission()

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "id": "gmail-message-001",
            "threadId": "thread-001",
        }
        mock_post.return_value = mock_response

        confirmation_id = self.request_confirmation()

        approval = self.approve_confirmation(confirmation_id)
        self.assertEqual(approval.status_code, 200)

        response = self.execute_confirmation(confirmation_id)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.SENT,
        )
        self.assertIsNotNone(self.draft.sent_at)

        confirmation = ToolExecutionConfirmation.objects.get(
            id=confirmation_id
        )
        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.CONSUMED,
        )

        self.assertEqual(mock_refresh.call_count, 1)
        self.assertEqual(mock_post.call_count, 1)

        request_body = mock_post.call_args.kwargs["json"]
        self.assertEqual(request_body["threadId"], "thread-001")

        raw_message = base64.urlsafe_b64decode(
            request_body["raw"]
            + "=" * (-len(request_body["raw"]) % 4)
        )
        parsed_message = BytesParser(
            policy=policy.default
        ).parsebytes(raw_message)

        self.assertEqual(
            parsed_message["In-Reply-To"],
            "<original-001@example.com>",
        )
        self.assertEqual(
            parsed_message["References"],
            "<older-001@example.com> <original-001@example.com>",
        )

        second_attempt = self.execute_confirmation(confirmation_id)
        self.assertEqual(second_attempt.status_code, 400)
        self.assertEqual(mock_post.call_count, 1)

    @patch(
        "gmail_integration.services.send_service.requests.post",
        side_effect=requests.exceptions.Timeout,
    )
    @patch(
        "gmail_integration.services.send_service.GmailTokenService.refresh_access_token",
        return_value="fake-access-token",
    )
    def test_network_failure_marks_unknown_and_never_retries(
        self,
        mock_refresh,
        mock_post,
    ):
        self.grant_send_permission()

        confirmation_id = self.request_confirmation()

        approval = self.approve_confirmation(confirmation_id)
        self.assertEqual(approval.status_code, 200)

        response = self.execute_confirmation(confirmation_id)
        self.assertEqual(response.status_code, 400)

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.SEND_UNKNOWN,
        )

        second_attempt = self.execute_confirmation(confirmation_id)
        self.assertEqual(second_attempt.status_code, 400)

        self.assertEqual(mock_post.call_count, 1)

    def test_expired_confirmation_releases_draft(self):
        self.grant_send_permission()

        confirmation_id = self.request_confirmation()

        confirmation = ToolExecutionConfirmation.objects.get(
            id=confirmation_id
        )
        confirmation.expires_at = timezone.now() - timedelta(minutes=1)
        confirmation.save(update_fields=["expires_at"])

        response = self.approve_confirmation(confirmation_id)

        self.assertEqual(response.status_code, 400)

        confirmation.refresh_from_db()
        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.EXPIRED,
        )

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.DRAFT,
        )

    def test_private_email_content_never_enters_tool_logs(self):
        self.grant_send_permission()

        confirmation_id = self.request_confirmation()

        confirmation = ToolExecutionConfirmation.objects.get(
            id=confirmation_id
        )
        log = confirmation.execution_log

        for private_value in (
            self.payload["subject"],
            self.payload["body"],
            self.payload["to"][0],
        ):
            self.assertNotIn(private_value, str(log.input_data))
            self.assertNotIn(private_value, str(log.output_data))
            self.assertNotIn(private_value, log.error_message)

        self.assertEqual(
            set(log.input_data.keys()),
            {"draft_id", "payload_sha256"},
        )

    def test_another_user_cannot_request_send(self):
        another_user = type(self.user).objects.create_user(
            username="gmail-send-other",
            email="gmail-send-other@example.com",
            password="TestPassword123!",
        )

        other_client = APIClient()
        other_client.force_authenticate(user=another_user)

        response = other_client.post(
            self.request_url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        self.draft.refresh_from_db()
        self.assertEqual(
            self.draft.status,
            GmailDraft.Status.DRAFT,
        )
