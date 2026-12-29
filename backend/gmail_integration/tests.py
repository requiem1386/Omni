
import hashlib
import secrets
import requests

from datetime import timedelta
from urllib.parse import parse_qs, urlparse
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet

from django.contrib.auth import get_user_model
from accounts.models import DeviceSession
from django.core.exceptions import (
    ImproperlyConfigured,
    ValidationError,
)
from django.test import TestCase, override_settings
from django.utils import timezone

from rest_framework.test import APIClient


from gmail_integration.models import (
    GmailConnection,
    GmailOAuthState,
    GmailSyncState,
)

from gmail_integration.services.encryption import (
    GmailEncryptionService,
)

from gmail_integration.services.oauth_service import (
    GMAIL_PROFILE_URL,
    GMAIL_SCOPES,
    GmailOAuthService,
)

from gmail_integration.services.token_service import (
    GmailTokenService,
)


from gmail_integration.services.message_service import (
    GmailMessageService,
)

User = get_user_model()


class GmailBaseTestCase(TestCase):
    def setUp(self):
        super().setUp()

        self.encryption_key = Fernet.generate_key().decode("ascii")

        self.settings_override = override_settings(
            GMAIL_TOKEN_ENCRYPTION_KEY=self.encryption_key,
            GOOGLE_OAUTH_CLIENT_ID="test-client-id",
            GOOGLE_OAUTH_CLIENT_SECRET="test-client-secret",
            GOOGLE_OAUTH_REDIRECT_URI=(
                "http://127.0.0.1:8000/api/gmail/oauth/callback/"
            ),
        )
        self.settings_override.enable()

        self.user = User.objects.create_user(
            username="gmail-test-user",
            email="gmail-test@example.com",
            password="test-password-123",
        )

    def tearDown(self):
        self.settings_override.disable()
        super().tearDown()


class GmailEncryptionTests(GmailBaseTestCase):

    def test_encrypt_and_decrypt_text(self):
        original = "sensitive-refresh-token"

        encrypted = GmailEncryptionService.encrypt_text(original)

        self.assertNotEqual(encrypted, original)

        decrypted = GmailEncryptionService.decrypt_text(encrypted)

        self.assertEqual(decrypted, original)

    def test_encrypt_and_decrypt_json(self):
        payload = {
            "to": "recipient@example.com",
            "subject": "Test subject",
            "body": "Private email content",
        }

        encrypted, digest = GmailEncryptionService.encrypt_json(
            payload
        )

        self.assertNotEqual(encrypted, str(payload))
        self.assertEqual(len(digest), 64)

        decrypted = GmailEncryptionService.decrypt_json(
            encrypted,
            digest,
        )

        self.assertEqual(decrypted, payload)

    def test_reject_modified_encrypted_text(self):
        encrypted = GmailEncryptionService.encrypt_text(
            "private-value"
        )

        modified = (
            encrypted[:-1]
            + ("A" if encrypted[-1] != "A" else "B")
        )

        with self.assertRaises(ValidationError):
            GmailEncryptionService.decrypt_text(modified)

    def test_reject_modified_json_digest(self):
        payload = {
            "subject": "Private subject",
            "body": "Private body",
        }

        encrypted, digest = GmailEncryptionService.encrypt_json(
            payload
        )

        modified_digest = (
            "0" if digest[0] != "0" else "1"
        ) + digest[1:]

        with self.assertRaises(ValidationError):
            GmailEncryptionService.decrypt_json(
                encrypted,
                modified_digest,
            )

    def test_reject_invalid_json_payload(self):
        encrypted = GmailEncryptionService.encrypt_text(
            '["not", "a", "dictionary"]'
        )

        digest = hashlib.sha256(
            '["not", "a", "dictionary"]'.encode("utf-8")
        ).hexdigest()

        with self.assertRaises(ValidationError):
            GmailEncryptionService.decrypt_json(
                encrypted,
                digest,
            )

    def test_reject_empty_text(self):
        with self.assertRaises(ValidationError):
            GmailEncryptionService.encrypt_text("")

        with self.assertRaises(ValidationError):
            GmailEncryptionService.decrypt_text("")


class GmailOAuthStartTests(GmailBaseTestCase):

    def test_start_creates_oauth_state(self):
        authorization_url = GmailOAuthService.start(self.user)

        self.assertTrue(
            authorization_url.startswith(
                "https://accounts.google.com/o/oauth2/v2/auth?"
            )
        )

        self.assertEqual(
            GmailOAuthState.objects.filter(
                user=self.user
            ).count(),
            1,
        )

    def test_start_generates_pkce_parameters(self):
        authorization_url = GmailOAuthService.start(self.user)

        query = parse_qs(
            urlparse(authorization_url).query
        )

        self.assertIn("code_challenge", query)
        self.assertEqual(
            query["code_challenge_method"][0],
            "S256",
        )

        self.assertIn("state", query)

        state = query["state"][0]

        state_hash = hashlib.sha256(
            state.encode("utf-8")
        ).hexdigest()

        oauth_state = GmailOAuthState.objects.get(
            state_hash=state_hash
        )

        verifier = GmailEncryptionService.decrypt_text(
            oauth_state.code_verifier_encrypted
        )

        expected_challenge = (
            GmailOAuthService._base64url(
                hashlib.sha256(
                    verifier.encode("ascii")
                ).digest()
            )
        )

        self.assertEqual(
            query["code_challenge"][0],
            expected_challenge,
        )

    def test_start_stores_state_hash_not_plain_state(self):
        authorization_url = GmailOAuthService.start(self.user)

        query = parse_qs(
            urlparse(authorization_url).query
        )

        state = query["state"][0]

        oauth_state = GmailOAuthState.objects.get(
            user=self.user
        )

        self.assertNotEqual(
            oauth_state.state_hash,
            state,
        )

        self.assertEqual(
            oauth_state.state_hash,
            hashlib.sha256(
                state.encode("utf-8")
            ).hexdigest(),
        )

    def test_start_requires_authenticated_user(self):
        anonymous_user = Mock()
        anonymous_user.is_authenticated = False

        with self.assertRaises(ValidationError):
            GmailOAuthService.start(anonymous_user)


class GmailOAuthCompleteTests(GmailBaseTestCase):

    def create_oauth_state(self, expires_at=None):
        state = secrets.token_urlsafe(32)

        verifier = "test-pkce-verifier-value"

        oauth_state = GmailOAuthState.objects.create(
            user=self.user,
            state_hash=hashlib.sha256(
                state.encode("utf-8")
            ).hexdigest(),
            code_verifier_encrypted=(
                GmailEncryptionService.encrypt_text(verifier)
            ),
            redirect_uri=(
                "http://127.0.0.1:8000/api/gmail/oauth/callback/"
            ),
            expires_at=(
                expires_at
                or timezone.now() + timedelta(minutes=10)
            ),
        )

        return state, verifier, oauth_state

    def mock_google_responses(
        self,
        refresh_token="test-refresh-token",
    ):
        token_data = {
            "access_token": "test-access-token",
            "expires_in": 3600,
            "scope": " ".join(GMAIL_SCOPES),
        }

        if refresh_token is not None:
            token_data["refresh_token"] = refresh_token

        token_response = Mock()
        token_response.status_code = 200
        token_response.json.return_value = token_data

        profile_response = Mock()
        profile_response.status_code = 200
        profile_response.json.return_value = {
            "emailAddress": "gmail-test@example.com",
            "messagesTotal": 10,
            "threadsTotal": 5,
            "historyId": "123456",
        }

        return token_response, profile_response

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_successful_oauth_connection(
        self,
        mock_post,
        mock_get,
    ):
        state, verifier, oauth_state = self.create_oauth_state()

        token_response, profile_response = (
            self.mock_google_responses()
        )

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        connection = GmailOAuthService.complete(
            state=state,
            code="test-authorization-code",
        )

        self.assertIsInstance(
            connection,
            GmailConnection,
        )

        self.assertEqual(
            connection.user,
            self.user,
        )

        self.assertEqual(
            connection.email_address,
            "gmail-test@example.com",
        )

        self.assertEqual(
            connection.status,
            GmailConnection.Status.CONNECTED,
        )

        self.assertTrue(
            connection.refresh_token_encrypted
        )

        decrypted_token = (
            GmailEncryptionService.decrypt_text(
                connection.refresh_token_encrypted
            )
        )

        self.assertEqual(
            decrypted_token,
            "test-refresh-token",
        )

        oauth_state.refresh_from_db()

        self.assertIsNotNone(
            oauth_state.consumed_at
        )

        mock_post.assert_called_once()
        self.assertIs(
            mock_post.call_args.kwargs["allow_redirects"],
            False,
        )

        mock_get.assert_called_once_with(
            GMAIL_PROFILE_URL,
            headers={
                "Authorization": "Bearer test-access-token"
            },
            timeout=GmailOAuthService.HTTP_TIMEOUT,
            allow_redirects=False,
        )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_oauth_state_cannot_be_reused(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        token_response, profile_response = (
            self.mock_google_responses()
        )

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        GmailOAuthService.complete(
            state=state,
            code="first-authorization-code",
        )

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="second-authorization-code",
            )

        self.assertEqual(
            mock_post.call_count,
            1,
        )

    def test_reject_expired_oauth_state(self):
        state, _, _ = self.create_oauth_state(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="test-code",
            )

    def test_reject_unknown_oauth_state(self):
        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state="unknown-state",
                code="test-code",
            )

    def test_reject_missing_state(self):
        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=None,
                code="test-code",
            )

    def test_reject_missing_authorization_code(self):
        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state="some-state",
                code=None,
            )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_google_token_error(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        response = Mock()
        response.status_code = 400

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="invalid-code",
            )

        mock_get.assert_not_called()

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_missing_access_token(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "scope": " ".join(GMAIL_SCOPES),
        }

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="test-code",
            )

        mock_get.assert_not_called()

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_missing_required_scopes(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "access_token": "test-access-token",
            "refresh_token": "test-refresh-token",
            "expires_in": 3600,
            "scope": GMAIL_SCOPES[0],
        }

        mock_post.return_value = response

        profile_response = Mock()
        profile_response.status_code = 200
        profile_response.json.return_value = {
            "emailAddress": "gmail-test@example.com",
        }

        mock_get.return_value = profile_response

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="test-code",
            )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_preserve_existing_refresh_token(
        self,
        mock_post,
        mock_get,
    ):
        old_token = "previous-refresh-token"

        old_encrypted_token = (
            GmailEncryptionService.encrypt_text(old_token)
        )

        GmailConnection.objects.create(
            user=self.user,
            email_address="gmail-test@example.com",
            google_account_id="gmail-test@example.com",
            refresh_token_encrypted=old_encrypted_token,
            granted_scopes=list(GMAIL_SCOPES),
            status=GmailConnection.Status.CONNECTED,
        )

        state, _, _ = self.create_oauth_state()

        token_response, profile_response = (
            self.mock_google_responses(
                refresh_token=None
            )
        )

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        connection = GmailOAuthService.complete(
            state=state,
            code="reconnect-code",
        )

        self.assertEqual(
            connection.refresh_token_encrypted,
            old_encrypted_token,
        )

        self.assertEqual(
            GmailConnection.objects.filter(
                user=self.user,
                email_address="gmail-test@example.com",
            ).count(),
            1,
        )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_invalid_gmail_profile(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        token_response, _ = self.mock_google_responses()

        mock_post.return_value = token_response

        profile_response = Mock()
        profile_response.status_code = 200
        profile_response.json.return_value = {}

        mock_get.return_value = profile_response

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="test-code",
            )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_profile_request_failure(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        token_response, _ = self.mock_google_responses()

        mock_post.return_value = token_response

        profile_response = Mock()
        profile_response.status_code = 403

        mock_get.return_value = profile_response

        with self.assertRaises(ValidationError):
            GmailOAuthService.complete(
                state=state,
                code="test-code",
            )



    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_invalid_refresh_token_values(
        self,
        mock_post,
        mock_get,
    ):
        invalid_tokens = ["", " ", 123, [], {}]

        for invalid_token in invalid_tokens:
            with self.subTest(refresh_token=repr(invalid_token)):
                state, _, _ = self.create_oauth_state()

                token_response, _ = self.mock_google_responses()
                token_data = token_response.json.return_value
                token_data["refresh_token"] = invalid_token

                mock_post.return_value = token_response

                with self.assertRaises(ValidationError):
                    GmailOAuthService.complete(
                        state=state,
                        code="test-code",
                    )

                mock_get.assert_not_called()
                mock_get.reset_mock()

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_invalid_scope_response_types(
        self,
        mock_post,
        mock_get,
    ):
        invalid_scopes = [None, "", "   ", [], {}, 123]

        for invalid_scope in invalid_scopes:
            with self.subTest(scope=repr(invalid_scope)):
                state, _, _ = self.create_oauth_state()

                token_response, profile_response = (
                    self.mock_google_responses()
                )

                token_response.json.return_value["scope"] = (
                    invalid_scope
                )

                mock_post.return_value = token_response
                mock_get.return_value = profile_response

                with self.assertRaises(ValidationError):
                    GmailOAuthService.complete(
                        state=state,
                        code="test-code",
                    )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reject_invalid_token_expiration_values(
        self,
        mock_post,
        mock_get,
    ):
        invalid_expirations = [
            True,
            False,
            0,
            -1,
            1.5,
            "3600",
        ]

        for invalid_expiration in invalid_expirations:
            with self.subTest(
                expires_in=repr(invalid_expiration)
            ):
                state, _, _ = self.create_oauth_state()

                token_response, profile_response = (
                    self.mock_google_responses()
                )

                token_response.json.return_value["expires_in"] = (
                    invalid_expiration
                )

                mock_post.return_value = token_response
                mock_get.return_value = profile_response

                with self.assertRaises(ValidationError):
                    GmailOAuthService.complete(
                        state=state,
                        code="test-code",
                    )

                self.assertFalse(
                    GmailConnection.objects.filter(
                        user=self.user,
                    ).exists()
                )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_initial_oauth_creates_sync_state_with_history_id(
        self,
        mock_post,
        mock_get,
    ):
        state, _, _ = self.create_oauth_state()

        token_response, profile_response = (
            self.mock_google_responses()
        )

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        connection = GmailOAuthService.complete(
            state=state,
            code="initial-authorization-code",
        )

        sync_state = GmailSyncState.objects.get(
            connection=connection
        )

        self.assertEqual(sync_state.last_history_id, "123456")

        self.assertEqual(
            GmailSyncState.objects.filter(
                connection=connection
            ).count(),
            1,
        )

    @patch(
        "gmail_integration.services.oauth_service.requests.get"
    )
    @patch(
        "gmail_integration.services.oauth_service.requests.post"
    )
    def test_reauthorization_preserves_existing_history_cursor(
        self,
        mock_post,
        mock_get,
    ):
        first_state, _, _ = self.create_oauth_state()

        token_response, profile_response = (
            self.mock_google_responses()
        )

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        connection = GmailOAuthService.complete(
            state=first_state,
            code="first-authorization-code",
        )

        sync_state = GmailSyncState.objects.get(
            connection=connection
        )

        sync_state.last_history_id = "999999"
        sync_state.save(
            update_fields=["last_history_id", "updated_at"]
        )

        second_state, _, _ = self.create_oauth_state()

        mock_post.return_value = token_response
        mock_get.return_value = profile_response

        reconnected = GmailOAuthService.complete(
            state=second_state,
            code="second-authorization-code",
        )

        self.assertEqual(reconnected.id, connection.id)

        sync_state.refresh_from_db()

        self.assertEqual(sync_state.last_history_id, "999999")

        self.assertEqual(
            GmailSyncState.objects.filter(
                connection=reconnected
            ).count(),
            1,
        )

# ============================================================
# Gmail OAuth API Tests
# ============================================================



class GmailOAuthAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def authenticate_user(self):
        response = self.client.post(
            "/api/auth/login/",
            {
                "username": "gmail-test-user",
                "password": "test-password-123",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        access_token = response.data["access"]

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {access_token}"
        )

        return response

    def test_oauth_start_rejects_anonymous_user(self):
        response = self.client.get(
            "/api/gmail/oauth/start/"
        )

        self.assertEqual(response.status_code, 401)

        self.assertEqual(
            GmailOAuthState.objects.filter(
                user=self.user
            ).count(),
            0,
        )

    def test_oauth_start_creates_authorization_url(self):
        self.authenticate_user()

        response = self.client.get(
            "/api/gmail/oauth/start/"
        )

        self.assertEqual(
            response.status_code,
            200,
            response.data,
        )

        self.assertTrue(
            response.data["authorization_url"]
        )

        authorization_url = response.data["authorization_url"]
        query = parse_qs(urlparse(authorization_url).query)

        self.assertEqual(
            query.get("response_type"),
            ["code"],
        )

        self.assertEqual(
            query.get("code_challenge_method"),
            ["S256"],
        )

        self.assertTrue(
            query.get("code_challenge")
        )

        self.assertTrue(
            query.get("state")
        )

        requested_scopes = set(
            query.get("scope", [""])[0].split()
        )

        self.assertIn(
            "https://www.googleapis.com/auth/gmail.readonly",
            requested_scopes,
        )

        self.assertIn(
            "https://www.googleapis.com/auth/gmail.send",
            requested_scopes,
        )

        self.assertEqual(
            GmailOAuthState.objects.filter(
                user=self.user
            ).count(),
            1,
        )

    def test_oauth_start_rejects_revoked_device_session(self):
        self.authenticate_user()

        device_session = DeviceSession.objects.get(
            user=self.user
        )

        device_session.is_active = False
        device_session.save(update_fields=["is_active"])

        response = self.client.get(
            "/api/gmail/oauth/start/"
        )

        self.assertEqual(response.status_code, 401)

        self.assertEqual(
            GmailOAuthState.objects.filter(
                user=self.user
            ).count(),
            0,
        )

    def test_oauth_callback_rejects_unknown_state(self):
        response = self.client.get(
            "/api/gmail/oauth/callback/",
            {
                "state": "unknown-state",
                "code": "test-code",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "http://localhost:3000/agents/social-media/gmail/?gmail_oauth=error",
        )
        self.assertEqual(GmailConnection.objects.count(), 0)

    def test_oauth_callback_handles_google_access_denial(self):
        response = self.client.get(
            "/api/gmail/oauth/callback/",
            {"error": "access_denied"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("gmail_oauth=error", response["Location"])
        self.assertEqual(GmailConnection.objects.count(), 0)

    def test_oauth_callback_ignores_external_redirect_parameter(self):
        response = self.client.get(
            "/api/gmail/oauth/callback/",
            {
                "error": "access_denied",
                "next": "https://evil.example",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response["Location"].startswith(
                "http://localhost:3000/agents/social-media/gmail/"
            )
        )
        self.assertNotIn("evil.example", response["Location"])

    @patch("gmail_integration.views.enqueue_gmail_initial_sync")
    @patch("gmail_integration.views.GmailOAuthService.complete")
    def test_oauth_callback_schedules_initial_sync_after_commit(
        self,
        mock_complete,
        mock_enqueue,
    ):
        connection = Mock(
            pk="a1b2c3d4-e5f6-4a7b-8c9d-0123456789ab",
            email_address="gmail-test@example.com",
            status=GmailConnection.Status.CONNECTED,
        )
        mock_complete.return_value = connection

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.get(
                "/api/gmail/oauth/callback/",
                {"state": "valid-state", "code": "valid-code"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "http://localhost:3000/agents/social-media/gmail/?gmail_oauth=success",
        )
        self.assertEqual(len(callbacks), 1)
        mock_complete.assert_called_once_with(
            state="valid-state",
            code="valid-code",
        )
        mock_enqueue.assert_called_once_with(str(connection.pk))

    @patch("gmail_integration.views.enqueue_gmail_initial_sync")
    @patch("gmail_integration.views.GmailOAuthService.complete")
    def test_oauth_callback_does_not_schedule_sync_when_oauth_fails(
        self,
        mock_complete,
        mock_enqueue,
    ):
        mock_complete.side_effect = ValidationError("OAuth failed")

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.get(
                "/api/gmail/oauth/callback/",
                {"state": "invalid-state", "code": "invalid-code"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("gmail_oauth=error", response["Location"])
        self.assertEqual(len(callbacks), 0)
        mock_enqueue.assert_not_called()



class GmailTokenServiceTests(GmailBaseTestCase):
    def create_connection(
        self,
        status=GmailConnection.Status.CONNECTED,
        refresh_token="test-refresh-token",
    ):
        encrypted_token = ""

        if refresh_token is not None:
            encrypted_token = GmailEncryptionService.encrypt_text(
                refresh_token
            )

        return GmailConnection.objects.create(
            user=self.user,
            google_account_id="test-google-account",
            email_address="gmail-token-test@example.com",
            refresh_token_encrypted=encrypted_token,
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            status=status,
        )

    def mock_successful_response(
        self,
        access_token="test-access-token",
        expires_in=3600,
    ):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {
            "access_token": access_token,
            "expires_in": expires_in,
            "token_type": "Bearer",
        }
        return response

    @patch("gmail_integration.services.token_service.requests.post")
    def test_refresh_access_token_success(self, mock_post):
        connection = self.create_connection()

        mock_post.return_value = self.mock_successful_response()

        before_refresh = timezone.now()

        access_token = GmailTokenService.refresh_access_token(
            connection
        )

        after_refresh = timezone.now()

        self.assertEqual(
            access_token,
            "test-access-token",
        )

        mock_post.assert_called_once_with(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": "test-client-id",
                "client_secret": "test-client-secret",
                "refresh_token": "test-refresh-token",
                "grant_type": "refresh_token",
            },
            timeout=GmailTokenService.HTTP_TIMEOUT,
            allow_redirects=False,
        )

        connection.refresh_from_db()

        self.assertIsNotNone(connection.token_expires_at)

        self.assertGreaterEqual(
            connection.token_expires_at,
            before_refresh + timedelta(seconds=3600),
        )

        self.assertLessEqual(
            connection.token_expires_at,
            after_refresh + timedelta(seconds=3600),
        )

        self.assertEqual(
            connection.status,
            GmailConnection.Status.CONNECTED,
        )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_invalid_grant_revokes_connection(self, mock_post):
        connection = self.create_connection()

        response = Mock()
        response.status_code = 400
        response.json.return_value = {
            "error": "invalid_grant",
        }

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        connection.refresh_from_db()

        self.assertEqual(
            connection.status,
            GmailConnection.Status.REVOKED,
        )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_server_error_does_not_revoke_connection(self, mock_post):
        connection = self.create_connection()

        response = Mock()
        response.status_code = 500
        response.json.return_value = {
            "error": "server_error",
        }

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        connection.refresh_from_db()

        self.assertEqual(
            connection.status,
            GmailConnection.Status.CONNECTED,
        )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_network_error_does_not_revoke_connection(self, mock_post):
        connection = self.create_connection()

        mock_post.side_effect = requests.Timeout(
            "Simulated timeout"
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        connection.refresh_from_db()

        self.assertEqual(
            connection.status,
            GmailConnection.Status.CONNECTED,
        )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_invalid_json_response_is_rejected(self, mock_post):
        connection = self.create_connection()

        response = Mock()
        response.status_code = 200
        response.json.side_effect = ValueError(
            "Invalid JSON"
        )

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        connection.refresh_from_db()

        self.assertEqual(
            connection.status,
            GmailConnection.Status.CONNECTED,
        )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_non_dictionary_response_is_rejected(self, mock_post):
        connection = self.create_connection()

        response = Mock()
        response.status_code = 200
        response.json.return_value = [
            "invalid",
            "response",
        ]

        mock_post.return_value = response

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

    @patch("gmail_integration.services.token_service.requests.post")
    def test_invalid_access_tokens_are_rejected(self, mock_post):
        connection = self.create_connection()

        invalid_tokens = [
            None,
            "",
            " ",
            123,
            [],
            {},
        ]

        for invalid_token in invalid_tokens:
            with self.subTest(access_token=invalid_token):
                response = Mock()
                response.status_code = 200
                response.json.return_value = {
                    "access_token": invalid_token,
                    "expires_in": 3600,
                }

                mock_post.return_value = response

                with self.assertRaises(ValidationError):
                    GmailTokenService.refresh_access_token(
                        connection
                    )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_invalid_expiration_values_are_rejected(self, mock_post):
        connection = self.create_connection()

        invalid_values = [
            None,
            True,
            False,
            0,
            -1,
            1.5,
            "3600",
            [],
            {},
        ]

        for invalid_value in invalid_values:
            with self.subTest(expires_in=invalid_value):
                response = Mock()
                response.status_code = 200
                response.json.return_value = {
                    "access_token": "test-access-token",
                    "expires_in": invalid_value,
                }

                mock_post.return_value = response

                with self.assertRaises(ValidationError):
                    GmailTokenService.refresh_access_token(
                        connection
                    )

    @patch("gmail_integration.services.token_service.requests.post")
    def test_revoked_connection_cannot_refresh(self, mock_post):
        connection = self.create_connection(
            status=GmailConnection.Status.REVOKED
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        mock_post.assert_not_called()

    @patch("gmail_integration.services.token_service.requests.post")
    def test_error_connection_cannot_refresh(self, mock_post):
        connection = self.create_connection(
            status=GmailConnection.Status.ERROR
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        mock_post.assert_not_called()

    @patch("gmail_integration.services.token_service.requests.post")
    def test_missing_refresh_token_is_rejected(self, mock_post):
        connection = self.create_connection(
            refresh_token=None
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        mock_post.assert_not_called()

    @patch("gmail_integration.services.token_service.requests.post")
    def test_invalid_encrypted_refresh_token_is_rejected(self, mock_post):
        connection = self.create_connection()

        connection.refresh_token_encrypted = "invalid-encrypted-token"
        connection.save(
            update_fields=["refresh_token_encrypted"]
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        mock_post.assert_not_called()

    @patch("gmail_integration.services.token_service.requests.post")
    def test_missing_oauth_configuration_is_rejected(self, mock_post):
        connection = self.create_connection()

        with override_settings(
            GOOGLE_OAUTH_CLIENT_ID="",
        ):
            with self.assertRaises(ImproperlyConfigured):
                GmailTokenService.refresh_access_token(connection)

        mock_post.assert_not_called()



    @patch("gmail_integration.services.token_service.requests.post")
    def test_stale_connection_cannot_refresh_after_disconnect(self, mock_post):
        connection = self.create_connection()
        stale_connection = GmailConnection.objects.get(pk=connection.pk)

        GmailConnection.objects.filter(pk=connection.pk).update(
            status=GmailConnection.Status.REVOKED,
            refresh_token_encrypted="",
            granted_scopes=[],
            token_expires_at=None,
        )

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(stale_connection)

        mock_post.assert_not_called()

    @patch("gmail_integration.services.token_service.requests.post")
    def test_refresh_does_not_overwrite_connection_disconnected_during_request(
        self,
        mock_post,
    ):
        connection = self.create_connection()

        def disconnect_during_refresh(*args, **kwargs):
            GmailConnection.objects.filter(pk=connection.pk).update(
                status=GmailConnection.Status.REVOKED,
                refresh_token_encrypted="",
                granted_scopes=[],
                token_expires_at=None,
            )
            return self.mock_successful_response()

        mock_post.side_effect = disconnect_during_refresh

        with self.assertRaises(ValidationError):
            GmailTokenService.refresh_access_token(connection)

        connection.refresh_from_db()

        self.assertEqual(
            connection.status,
            GmailConnection.Status.REVOKED,
        )
        self.assertEqual(connection.refresh_token_encrypted, "")

class GmailMessageServiceTests(GmailBaseTestCase):

    def create_connection(
        self,
        status=GmailConnection.Status.CONNECTED,
        scopes=None,
    ):
        if scopes is None:
            scopes = [
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ]

        encrypted_token = GmailEncryptionService.encrypt_text(
            "test-refresh-token"
        )

        return GmailConnection.objects.create(
            user=self.user,
            google_account_id="message-test-account",
            email_address="gmail-message-test@example.com",
            refresh_token_encrypted=encrypted_token,
            granted_scopes=scopes,
            status=status,
        )

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_stale_connection_is_rejected_after_disconnect(
        self,
        mock_get,
        mock_refresh,
    ):
        connection = self.create_connection()
        stale_connection = GmailConnection.objects.get(pk=connection.pk)

        GmailConnection.objects.filter(pk=connection.pk).update(
            status=GmailConnection.Status.REVOKED,
            refresh_token_encrypted="",
            granted_scopes=[],
            token_expires_at=None,
        )

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(stale_connection)

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_stale_connection_with_removed_read_scope_is_rejected(
        self,
        mock_get,
        mock_refresh,
    ):
        connection = self.create_connection()
        stale_connection = GmailConnection.objects.get(pk=connection.pk)

        GmailConnection.objects.filter(pk=connection.pk).update(
            granted_scopes=[],
        )

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(stale_connection)

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()
    @staticmethod
    def make_response(status_code=200, data=None):
        response = Mock()
        response.status_code = status_code
        response.json.return_value = {} if data is None else data
        return response

    @staticmethod
    def encode_body(value):
        import base64

        return base64.urlsafe_b64encode(
            value.encode("utf-8")
        ).decode("ascii").rstrip("=")

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_list_messages_success(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "messages": [
                {"id": "message_123", "threadId": "thread_123"},
                {"id": "message_456", "threadId": "thread_456"},
            ],
            "nextPageToken": "next-page-token",
            "resultSizeEstimate": 42,
        })

        result = GmailMessageService.list_messages(
            connection,
            query="is:unread in:inbox",
            max_results=10,
            page_token="previous-page-token",
        )

        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(result["messages"][0]["id"], "message_123")
        self.assertEqual(result["next_page_token"], "next-page-token")
        self.assertEqual(result["result_size_estimate"], 42)

        mock_refresh.assert_called_once_with(connection)

        self.assertEqual(
            mock_get.call_args.kwargs["params"],
            {
                "maxResults": 10,
                "q": "is:unread in:inbox",
                "pageToken": "previous-page-token",
            },
        )

        self.assertFalse(
            mock_get.call_args.kwargs["allow_redirects"]
        )

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_list_messages_default_parameters(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "messages": [],
            "resultSizeEstimate": 0,
        })

        result = GmailMessageService.list_messages(connection)

        self.assertEqual(result["messages"], [])
        self.assertIsNone(result["next_page_token"])
        self.assertEqual(result["result_size_estimate"], 0)

        self.assertEqual(
            mock_get.call_args.kwargs["params"],
            {"maxResults": 25},
        )

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_max_results(self, mock_get, mock_refresh):
        connection = self.create_connection()

        for value in [0, -1, 101, True, False, 1.5, "25"]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    GmailMessageService.list_messages(
                        connection,
                        max_results=value,
                    )

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_query(self, mock_get, mock_refresh):
        connection = self.create_connection()

        for value in [None, 123, [], {}, "x" * 501]:
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(ValidationError):
                    GmailMessageService.list_messages(
                        connection,
                        query=value,
                    )

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_page_token(self, mock_get, mock_refresh):
        connection = self.create_connection()

        for value in ["", " ", 123, [], {}, "x" * 4097]:
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(ValidationError):
                    GmailMessageService.list_messages(
                        connection,
                        page_token=value,
                    )

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_read_scope_is_required(self, mock_get, mock_refresh):
        connection = self.create_connection(
            scopes=["https://www.googleapis.com/auth/gmail.send"]
        )

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_revoked_connection_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection(
            status=GmailConnection.Status.REVOKED
        )

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_message_entry_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "messages": [
                {"id": "valid-id", "threadId": "valid-thread"},
                {"id": "invalid id!", "threadId": "valid-thread"},
            ],
            "resultSizeEstimate": 2,
        })

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_list_response_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        invalid_responses = [
            {"messages": {}, "resultSizeEstimate": 0},
            {"messages": [], "nextPageToken": 123, "resultSizeEstimate": 0},
            {"messages": [], "resultSizeEstimate": -1},
            {"messages": [], "resultSizeEstimate": True},
        ]

        for payload in invalid_responses:
            with self.subTest(payload=payload):
                mock_get.return_value = self.make_response(data=payload)

                with self.assertRaises(ValidationError):
                    GmailMessageService.list_messages(connection)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_get_message_plain_text_success(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        body = "Hello from Gmail!\nThis is a test message."

        mock_get.return_value = self.make_response(data={
            "id": "message_123",
            "threadId": "thread_123",
            "labelIds": ["INBOX", "UNREAD"],
            "snippet": "Hello from Gmail",
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "From", "value": "sender@example.com"},
                    {"name": "To", "value": "receiver@example.com"},
                    {"name": "Subject", "value": "Test subject"},
                    {"name": "Message-ID", "value": "<message-123@example.com>"},
                    {"name": "References", "value": "<older-message@example.com>"},
                    {"name": "Date", "value": "Sat, 05 Dec 2026 10:00:00 +0000"},
                ],
                "body": {"data": self.encode_body(body)},
            },
        })

        result = GmailMessageService.get_message(
            connection,
            "message_123",
        )

        self.assertEqual(result["id"], "message_123")
        self.assertEqual(result["thread_id"], "thread_123")
        self.assertEqual(result["from"], "sender@example.com")
        self.assertEqual(result["to"], "receiver@example.com")
        self.assertEqual(result["subject"], "Test subject")
        self.assertEqual(result["message_id_header"], "<message-123@example.com>")
        self.assertEqual(result["references"], "<older-message@example.com>")
        self.assertEqual(result["text_body"], body)
        self.assertEqual(result["plain_text"], body)
        self.assertTrue(result["is_unread"])
        self.assertIsNotNone(result["date"])

        self.assertEqual(
            mock_get.call_args.kwargs["params"],
            {"format": "full"},
        )

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_get_message_html_fallback(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        html = (
            "<html><body><h1>Hello</h1>"
            "<p>Important email content</p>"
            "<script>hidden_script()</script>"
            "<style>hidden_style</style>"
            "</body></html>"
        )

        mock_get.return_value = self.make_response(data={
            "id": "message_html",
            "threadId": "thread_html",
            "labelIds": ["INBOX"],
            "snippet": "Hello",
            "payload": {
                "mimeType": "text/html",
                "body": {"data": self.encode_body(html)},
            },
        })

        result = GmailMessageService.get_message(
            connection,
            "message_html",
        )

        self.assertIn("Hello", result["text_body"])
        self.assertIn("Important email content", result["text_body"])
        self.assertNotIn("hidden_script", result["text_body"])
        self.assertNotIn("hidden_style", result["text_body"])
        self.assertIn("<script>", result["html_body"])
        self.assertFalse(result["is_unread"])

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_nested_mime_parts(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "id": "message_mime",
            "threadId": "thread_mime",
            "labelIds": [],
            "snippet": "Multipart email",
            "payload": {
                "mimeType": "multipart/alternative",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {
                            "data": self.encode_body("Plain text content")
                        },
                    },
                    {
                        "mimeType": "text/html",
                        "body": {
                            "data": self.encode_body("<p>HTML content</p>")
                        },
                    },
                ],
            },
        })

        result = GmailMessageService.get_message(
            connection,
            "message_mime",
        )

        self.assertIn("Plain text content", result["text_body"])
        self.assertIn("HTML content", result["html_body"])

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_attachment_is_excluded_from_body(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "id": "message_attachment",
            "threadId": "thread_attachment",
            "labelIds": [],
            "snippet": "Email with attachment",
            "payload": {
                "mimeType": "multipart/mixed",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {
                            "data": self.encode_body("Visible email text")
                        },
                    },
                    {
                        "mimeType": "text/plain",
                        "filename": "private.txt",
                        "headers": [
                            {
                                "name": "Content-Disposition",
                                "value": "attachment; filename=private.txt",
                            }
                        ],
                        "body": {
                            "data": self.encode_body("Attachment content")
                        },
                    },
                ],
            },
        })

        result = GmailMessageService.get_message(
            connection,
            "message_attachment",
        )

        self.assertEqual(result["text_body"], "Visible email text")
        self.assertNotIn("Attachment content", result["text_body"])

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_message_id_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()

        invalid_ids = [
            "",
            None,
            123,
            "message id",
            "../messages",
            "message@example.com",
            "x" * 256,
        ]

        for value in invalid_ids:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    GmailMessageService.get_message(connection, value)

        mock_refresh.assert_not_called()
        mock_get.assert_not_called()

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_mismatched_message_id_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "id": "different_message",
            "threadId": "thread_123",
            "labelIds": [],
            "payload": {},
        })

        with self.assertRaises(ValidationError):
            GmailMessageService.get_message(connection, "message_123")

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_labels_are_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "id": "message_123",
            "threadId": "thread_123",
            "labelIds": "UNREAD",
            "payload": {},
        })

        with self.assertRaises(ValidationError):
            GmailMessageService.get_message(connection, "message_123")

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_payload_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.return_value = self.make_response(data={
            "id": "message_123",
            "threadId": "thread_123",
            "labelIds": [],
            "payload": [],
        })

        with self.assertRaises(ValidationError):
            GmailMessageService.get_message(connection, "message_123")

    def test_invalid_encoded_body_is_rejected(self):
        for value in ["%%%invalid-base64%%%", "ééé"]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    GmailMessageService._decode_body(value)

    def test_oversized_body_is_rejected(self):
        oversized = "A" * (
            GmailMessageService.MAX_BODY_SIZE + 100
        )

        encoded = self.encode_body(oversized)

        with self.assertRaises(ValidationError):
            GmailMessageService._decode_body(encoded)

    def test_html_extractor_ignores_script_and_style(self):
        html = (
            "<div>Visible text</div>"
            "<script>hidden_script()</script>"
            "<style>hidden_style</style>"
        )

        result = GmailMessageService._extract_html_text(html)

        self.assertIn("Visible text", result)
        self.assertNotIn("hidden_script", result)
        self.assertNotIn("hidden_style", result)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_http_errors_are_handled(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        for status_code in [401, 403, 404, 500]:
            with self.subTest(status_code=status_code):
                mock_get.return_value = self.make_response(
                    status_code=status_code
                )

                with self.assertRaises(ValidationError):
                    GmailMessageService.list_messages(connection)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_network_error_is_handled(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        mock_get.side_effect = requests.Timeout("Simulated timeout")

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_invalid_json_is_handled(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        response = Mock()
        response.status_code = 200
        response.json.side_effect = ValueError("Invalid JSON")
        mock_get.return_value = response

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

    @patch("gmail_integration.services.message_service.GmailTokenService.refresh_access_token")
    @patch("gmail_integration.services.message_service.requests.get")
    def test_non_dictionary_response_is_rejected(self, mock_get, mock_refresh):
        connection = self.create_connection()
        mock_refresh.return_value = "temporary-access-token"

        response = Mock()
        response.status_code = 200
        response.json.return_value = ["invalid", "response"]
        mock_get.return_value = response

        with self.assertRaises(ValidationError):
            GmailMessageService.list_messages(connection)

class GmailAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.other_user = User.objects.create_user(
            username="gmail-other-user",
            email="gmail-other@example.com",
            password="test-password-456",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.connection = self.create_connection()

        self.other_connection = GmailConnection.objects.create(
            user=self.other_user,
            google_account_id="other-google-account",
            email_address="other-gmail@example.com",
            refresh_token_encrypted="",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
            status=GmailConnection.Status.CONNECTED,
        )

    def create_connection(self):
        encrypted_token = GmailEncryptionService.encrypt_text(
            "test-refresh-token"
        )

        return GmailConnection.objects.create(
            user=self.user,
            google_account_id="api-test-account",
            email_address="api-test@example.com",
            refresh_token_encrypted=encrypted_token,
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.send",
            ],
            status=GmailConnection.Status.CONNECTED,
        )

    def test_connections_returns_only_current_users_accounts(self):
        response = self.client.get("/api/gmail/connections/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["connections"][0]["email"],
            "api-test@example.com",
        )

        returned_ids = [
            item["id"]
            for item in response.data["connections"]
        ]

        self.assertIn(str(self.connection.id), returned_ids)
        self.assertNotIn(str(self.other_connection.id), returned_ids)

    def test_connections_requires_authentication(self):
        anonymous_client = APIClient()

        response = anonymous_client.get(
            "/api/gmail/connections/"
        )

        self.assertIn(response.status_code, [401, 403])

    def test_message_list_requires_connection_id(self):
        response = self.client.get(
            "/api/gmail/messages/"
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["success"])

    def test_message_list_rejects_invalid_connection_id(self):
        response = self.client.get(
            "/api/gmail/messages/",
            {"connection_id": "not-a-uuid"},
        )

        self.assertEqual(response.status_code, 404)

    @patch("gmail_integration.views.GmailMessageService.list_messages")
    def test_message_list_success(self, mock_list):
        mock_list.return_value = {
            "messages": [
                {
                    "id": "message_123",
                    "thread_id": "thread_123",
                },
            ],
            "next_page_token": "next-token",
            "result_size_estimate": 15,
        }

        response = self.client.get(
            "/api/gmail/messages/",
            {
                "connection_id": str(self.connection.id),
                "q": "is:unread",
                "max_results": "10",
                "page_token": "previous-token",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(response.data["email"], self.connection.email_address)
        self.assertEqual(len(response.data["messages"]), 1)
        self.assertEqual(
            response.data["next_page_token"],
            "next-token",
        )

        mock_list.assert_called_once_with(
            connection=self.connection,
            query="is:unread",
            max_results=10,
            page_token="previous-token",
        )

    @patch("gmail_integration.views.GmailMessageService.list_messages")
    def test_message_list_prevents_cross_user_access(self, mock_list):
        response = self.client.get(
            "/api/gmail/messages/",
            {
                "connection_id": str(self.other_connection.id),
            },
        )

        self.assertEqual(response.status_code, 404)
        mock_list.assert_not_called()

    @patch("gmail_integration.views.GmailMessageService.list_messages")
    def test_message_list_handles_service_validation_error(self, mock_list):
        mock_list.side_effect = ValidationError(
            "Gmail read permission is unavailable."
        )

        response = self.client.get(
            "/api/gmail/messages/",
            {
                "connection_id": str(self.connection.id),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["success"])

    def test_message_detail_requires_connection_id(self):
        response = self.client.get(
            "/api/gmail/messages/message_123/"
        )

        self.assertEqual(response.status_code, 400)

    @patch("gmail_integration.views.GmailMessageStorageService.save_message")
    @patch("gmail_integration.views.GmailMessageService.get_message")
    def test_message_detail_success(self, mock_get, mock_save):
        mock_get.return_value = {
            "id": "message_123",
            "thread_id": "thread_123",
            "subject": "Test email",
            "from": "sender@example.com",
            "to": "api-test@example.com",
            "text_body": "Hello from Gmail",
            "is_unread": True,
        }

        response = self.client.get(
            "/api/gmail/messages/message_123/",
            {
                "connection_id": str(self.connection.id),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["success"])
        self.assertEqual(
            response.data["message"]["subject"],
            "Test email",
        )

        mock_get.assert_called_once_with(
            connection=self.connection,
            message_id="message_123",
        )

        mock_save.assert_not_called()

    @patch("gmail_integration.views.GmailMessageService.get_message")
    def test_message_detail_prevents_cross_user_access(self, mock_get):
        response = self.client.get(
            "/api/gmail/messages/message_123/",
            {
                "connection_id": str(self.other_connection.id),
            },
        )

        self.assertEqual(response.status_code, 404)
        mock_get.assert_not_called()

    @patch("gmail_integration.views.GmailMessageService.get_message")
    def test_message_detail_handles_invalid_message(self, mock_get):
        mock_get.side_effect = ValidationError(
            "The Gmail message ID is invalid."
        )

        response = self.client.get(
            "/api/gmail/messages/invalid-message/",
            {
                "connection_id": str(self.connection.id),
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["success"])

    @patch("gmail_integration.views.GmailMessageService.get_message")
    def test_message_detail_requires_authentication(self, mock_get):
        anonymous_client = APIClient()

        response = anonymous_client.get(
            "/api/gmail/messages/message_123/",
            {
                "connection_id": str(self.connection.id),
            },
        )

        self.assertIn(response.status_code, [401, 403])
        mock_get.assert_not_called()

    @patch("gmail_integration.views.GmailMessageService.list_messages")
    def test_message_list_rejects_non_integer_max_results(self, mock_list):
        response = self.client.get(
            "/api/gmail/messages/",
            {
                "connection_id": str(self.connection.id),
                "max_results": "invalid",
            },
        )

        self.assertEqual(response.status_code, 400)
        mock_list.assert_not_called()

    @patch("gmail_integration.views.GmailMessageService.list_messages")
    def test_message_list_handles_missing_gmail_connection(self, mock_list):
        response = self.client.get(
            "/api/gmail/messages/",
            {
                "connection_id": str(self.other_connection.id),
            },
        )

        self.assertEqual(response.status_code, 404)
        mock_list.assert_not_called()

from django.db import IntegrityError, transaction
from gmail_integration.models import GmailMessage


class GmailMessageModelTests(GmailBaseTestCase):
    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="gmail-storage-test@example.com",
            google_account_id="test-google-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

    def create_encrypted_message(self, message_id, connection=None):
        payload = {
            "subject": "Confidential project information",
            "from": "sender@example.com",
            "to": "recipient@example.com",
            "text_body": "This is a private email body.",
            "labels": ["INBOX", "IMPORTANT"],
        }

        encrypted_payload, digest = (
            GmailEncryptionService.encrypt_json(payload)
        )

        message = GmailMessage.objects.create(
            connection=connection or self.connection,
            message_id=message_id,
            thread_id="thread-test-001",
            history_id="123456",
            encrypted_payload=encrypted_payload,
            payload_sha256=digest,
        )

        return message, payload

    def test_message_payload_is_encrypted_at_rest(self):
        message, original_payload = self.create_encrypted_message(
            "message-encrypted-001"
        )

        self.assertNotIn(
            original_payload["subject"],
            message.encrypted_payload,
        )
        self.assertNotIn(
            original_payload["text_body"],
            message.encrypted_payload,
        )

        decrypted = GmailEncryptionService.decrypt_json(
            message.encrypted_payload,
            message.payload_sha256,
        )

        self.assertEqual(decrypted, original_payload)

    def test_message_payload_rejects_modified_digest(self):
        message, _ = self.create_encrypted_message(
            "message-tampered-001"
        )

        with self.assertRaises(ValidationError):
            GmailEncryptionService.decrypt_json(
                message.encrypted_payload,
                "0" * 64,
            )

    def test_duplicate_message_id_is_rejected_per_connection(self):
        self.create_encrypted_message("duplicate-message-001")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_encrypted_message(
                    "duplicate-message-001"
                )

    def test_same_message_id_is_allowed_for_different_connections(self):
        self.create_encrypted_message("shared-message-001")

        another_connection = GmailConnection.objects.create(
            user=self.user,
            email_address="another-gmail@example.com",
            google_account_id="another-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        second_message, _ = self.create_encrypted_message(
            "shared-message-001",
            connection=another_connection,
        )

        self.assertEqual(
            GmailMessage.objects.filter(
                message_id="shared-message-001"
            ).count(),
            2,
        )
        self.assertEqual(
            second_message.connection,
            another_connection,
        )

    def test_default_processing_status_is_pending(self):
        message, _ = self.create_encrypted_message(
            "pending-message-001"
        )

        self.assertEqual(
            message.processing_status,
            GmailMessage.ProcessingStatus.PENDING,
        )

    def test_message_is_owned_through_its_connection(self):
        message, _ = self.create_encrypted_message(
            "owned-message-001"
        )

        self.assertEqual(message.connection.user, self.user)
        self.assertEqual(message.connection_id, self.connection.id)

from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)


class GmailMessageStorageServiceTests(GmailBaseTestCase):
    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="storage-service@example.com",
            google_account_id="storage-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        self.normalized_message = {
            "id": "storage-message-001",
            "thread_id": "storage-thread-001",
            "label_ids": ["INBOX", "IMPORTANT"],
            "snippet": "Private email preview",
            "from": "sender@example.com",
            "to": "recipient@example.com",
            "cc": "",
            "subject": "Private project update",
            "message_id_header": "<storage-001@example.com>",
            "references": "<older-storage@example.com>",
            "text_body": "This is a confidential message body.",
            "html_body": "",
            "plain_text": "This is a confidential message body.",
            "is_unread": True,
            "date": timezone.now(),
        }

    def test_save_message_encrypts_private_fields(self):
        message, created = (
            GmailMessageStorageService.save_message(
                self.connection,
                self.normalized_message,
                history_id="history-100",
            )
        )

        self.assertTrue(created)

        self.assertNotIn(
            self.normalized_message["subject"],
            message.encrypted_payload,
        )

        self.assertNotIn(
            self.normalized_message["text_body"],
            message.encrypted_payload,
        )

        self.assertNotIn(
            self.normalized_message["from"],
            message.encrypted_payload,
        )

        restored = GmailMessageStorageService.get_message(
            self.connection,
            message.message_id,
        )

        self.assertEqual(
            restored["subject"],
            self.normalized_message["subject"],
        )
        self.assertEqual(
            restored["references"],
            self.normalized_message["references"],
        )

        self.assertEqual(
            restored["references"],
            self.normalized_message["references"],
        )
        self.assertEqual(
            restored["text_body"],
            self.normalized_message["text_body"],
        )

        self.assertEqual(
            restored["label_ids"],
            self.normalized_message["label_ids"],
        )

    def test_saving_same_message_updates_existing_record(self):
        first, created_first = (
            GmailMessageStorageService.save_message(
                self.connection,
                self.normalized_message,
                history_id="history-100",
            )
        )

        updated_payload = {
            **self.normalized_message,
            "subject": "Updated project subject",
            "text_body": "Updated private message body.",
        }

        second, created_second = (
            GmailMessageStorageService.save_message(
                self.connection,
                updated_payload,
                history_id="history-200",
            )
        )

        self.assertTrue(created_first)
        self.assertFalse(created_second)

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            GmailMessage.objects.filter(
                connection=self.connection,
                message_id="storage-message-001",
            ).count(),
            1,
        )

        restored = GmailMessageStorageService.get_message(
            self.connection,
            "storage-message-001",
        )

        self.assertEqual(
            restored["subject"],
            "Updated project subject",
        )

        self.assertEqual(restored["history_id"], "history-200")

    def test_get_message_rejects_tampered_payload(self):
        message, _ = GmailMessageStorageService.save_message(
            self.connection,
            self.normalized_message,
        )

        message.payload_sha256 = "0" * 64
        message.save(update_fields=["payload_sha256"])

        with self.assertRaises(ValidationError):
            GmailMessageStorageService.get_message(
                self.connection,
                message.message_id,
            )

    def test_get_message_cannot_read_another_connection(self):
        GmailMessageStorageService.save_message(
            self.connection,
            self.normalized_message,
        )

        another_connection = GmailConnection.objects.create(
            user=self.user,
            email_address="storage-other@example.com",
            google_account_id="storage-other-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        with self.assertRaises(ValidationError):
            GmailMessageStorageService.get_message(
                another_connection,
                "storage-message-001",
            )

    def test_save_message_rejects_revoked_connection(self):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            GmailMessageStorageService.save_message(
                self.connection,
                self.normalized_message,
            )

    def test_save_message_rejects_invalid_message_data(self):
        invalid_message = {
            **self.normalized_message,
            "is_unread": "yes",
        }

        with self.assertRaises(ValidationError):
            GmailMessageStorageService.save_message(
                self.connection,
                invalid_message,
            )

    def test_save_message_rejects_naive_datetime(self):
        invalid_message = {
            **self.normalized_message,
            "date": timezone.now().replace(tzinfo=None),
        }

        with self.assertRaises(ValidationError):
            GmailMessageStorageService.save_message(
                self.connection,
                invalid_message,
            )

    def test_save_message_preserves_processing_status_on_update(self):
        message, _ = GmailMessageStorageService.save_message(
            self.connection,
            self.normalized_message,
        )

        message.processing_status = (
            GmailMessage.ProcessingStatus.ANALYZED
        )
        message.save(update_fields=["processing_status"])

        updated_payload = {
            **self.normalized_message,
            "subject": "Another subject",
        }

        updated_message, created = (
            GmailMessageStorageService.save_message(
                self.connection,
                updated_payload,
            )
        )

        self.assertFalse(created)

        self.assertEqual(
            updated_message.processing_status,
            GmailMessage.ProcessingStatus.ANALYZED,
        )


