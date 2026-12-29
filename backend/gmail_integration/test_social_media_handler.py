from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model

from gmail_integration.models import GmailConnection
from gmail_integration.tests import GmailBaseTestCase
from ai_engine.agents.handlers.social_media_gmail import (
    SocialMediaGmailHandler,
)

User = get_user_model()


class SocialMediaGmailHandlerSecurityTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="handler-test@example.com",
            google_account_id="handler-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

    @patch(
        "ai_engine.agents.handlers.social_media_gmail.GmailAnalysisService"
    )
    def test_handler_discards_private_analysis_result(self, mock_service):
        private_analysis = {
            "summary": "SECRET_PRIVATE_EMAIL_SUMMARY",
            "action_items": ["SECRET_PRIVATE_ACTION"],
        }

        mock_service.return_value.analyze_message.return_value = (
            private_analysis
        )

        result = SocialMediaGmailHandler.process_message(
            user=self.user,
            connection_id=self.connection.id,
            message_id="message_123",
        )

        mock_service.return_value.analyze_message.assert_called_once_with(
            self.connection,
            "message_123",
        )

        self.assertEqual(
            result,
            {
                "status": "processed",
                "message_id": "message_123",
                "analyzed": True,
            },
        )

        self.assertNotIn("summary", result)
        self.assertNotIn("action_items", result)
        self.assertNotIn(
            "SECRET_PRIVATE_EMAIL_SUMMARY",
            str(result),
        )

    @patch(
        "ai_engine.agents.handlers.social_media_gmail.GmailAnalysisService"
    )
    def test_user_cannot_process_another_users_message(
        self,
        mock_service,
    ):
        another_user = User.objects.create_user(
            username="another-gmail-user",
            email="another-gmail-user@example.com",
            password="TestPassword123!",
        )

        another_connection = GmailConnection.objects.create(
            user=another_user,
            email_address="another-account@example.com",
            google_account_id="another-google-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        with self.assertRaises(ValidationError):
            SocialMediaGmailHandler.process_message(
                user=self.user,
                connection_id=another_connection.id,
                message_id="message_123",
            )

        mock_service.return_value.analyze_message.assert_not_called()

    @patch(
        "ai_engine.agents.handlers.social_media_gmail.GmailAnalysisService"
    )
    def test_revoked_connection_cannot_process_message(
        self,
        mock_service,
    ):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            SocialMediaGmailHandler.process_message(
                user=self.user,
                connection_id=self.connection.id,
                message_id="message_123",
            )

        mock_service.return_value.analyze_message.assert_not_called()

    @patch(
        "ai_engine.agents.handlers.social_media_gmail.GmailAnalysisService"
    )
    def test_unauthenticated_user_cannot_process_message(
        self,
        mock_service,
    ):
        from django.contrib.auth.models import AnonymousUser

        with self.assertRaises(ValidationError):
            SocialMediaGmailHandler.process_message(
                user=AnonymousUser(),
                connection_id=self.connection.id,
                message_id="message_123",
            )

        mock_service.return_value.analyze_message.assert_not_called()
