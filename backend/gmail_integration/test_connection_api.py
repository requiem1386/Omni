from unittest.mock import Mock, patch

import requests
from django.utils import timezone
from rest_framework.test import APIClient

from gmail_integration.models import GmailConnection
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.tests import GmailBaseTestCase


class GmailConnectionDisconnectAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        encrypted_token = GmailEncryptionService.encrypt_text(
            "disconnect-refresh-token"
        )

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="disconnect-test@example.com",
            google_account_id="disconnect-test-account",
            refresh_token_encrypted=encrypted_token,
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            token_expires_at=timezone.now(),
        )

        self.url = (
            f"/api/gmail/connections/{self.connection.id}/disconnect/"
        )

    @patch("gmail_integration.services.connection_service.requests.post")
    def test_owner_can_disconnect_connection(self, mock_post):
        mock_post.return_value = Mock(status_code=200)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(response.data["status"], "revoked")
        self.assertEqual(
            response.data["google_revocation"],
            "revoked",
        )

        self.connection.refresh_from_db()

        self.assertEqual(
            self.connection.status,
            GmailConnection.Status.REVOKED,
        )
        self.assertEqual(self.connection.refresh_token_encrypted, "")
        self.assertEqual(self.connection.granted_scopes, [])
        self.assertIsNone(self.connection.token_expires_at)

        mock_post.assert_called_once()

    @patch("gmail_integration.services.connection_service.requests.post")
    def test_local_disconnect_succeeds_when_google_is_unavailable(
        self,
        mock_post,
    ):
        mock_post.side_effect = requests.Timeout()

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(
            response.data["google_revocation"],
            "unavailable",
        )

        self.connection.refresh_from_db()

        self.assertEqual(
            self.connection.status,
            GmailConnection.Status.REVOKED,
        )
        self.assertEqual(self.connection.refresh_token_encrypted, "")

    @patch("gmail_integration.services.connection_service.requests.post")
    def test_another_user_cannot_disconnect_connection(self, mock_post):
        another_user = type(self.user).objects.create_user(
            username="disconnect-other",
            email="disconnect-other@example.com",
            password="TestPassword123!",
        )

        other_client = APIClient()
        other_client.force_authenticate(user=another_user)

        response = other_client.post(self.url)

        self.assertEqual(response.status_code, 404)
        mock_post.assert_not_called()

        self.connection.refresh_from_db()
        self.assertEqual(
            self.connection.status,
            GmailConnection.Status.CONNECTED,
        )

    def test_unauthenticated_user_cannot_disconnect(self):
        client = APIClient()

        response = client.post(self.url)

        self.assertEqual(response.status_code, 401)

    @patch("gmail_integration.services.connection_service.requests.post")
    def test_disconnect_without_refresh_token(self, mock_post):
        self.connection.refresh_token_encrypted = ""
        self.connection.save(update_fields=["refresh_token_encrypted"])

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(
            response.data["google_revocation"],
            "not_available",
        )

        self.connection.refresh_from_db()
        self.assertEqual(
            self.connection.status,
            GmailConnection.Status.REVOKED,
        )
        mock_post.assert_not_called()

    @patch("gmail_integration.services.connection_service.requests.post")
    def test_already_revoked_google_token_is_handled(self, mock_post):
        mock_post.return_value = Mock(status_code=400)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["google_revocation"],
            "already_revoked",
        )

        self.connection.refresh_from_db()
        self.assertEqual(
            self.connection.status,
            GmailConnection.Status.REVOKED,
        )
