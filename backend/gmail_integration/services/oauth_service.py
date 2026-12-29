
import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import requests

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from gmail_integration.models import GmailConnection, GmailOAuthState, GmailSyncState
from gmail_integration.services.encryption import GmailEncryptionService


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_PROFILE_URL = (
    "https://gmail.googleapis.com/gmail/v1/users/me/profile"
)

GMAIL_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
)


class GmailOAuthService:
    STATE_TTL_MINUTES = 10
    HTTP_TIMEOUT = 15

    @classmethod
    def _configuration(cls):
        client_id = getattr(
            settings,
            "GOOGLE_OAUTH_CLIENT_ID",
            None,
        )
        client_secret = getattr(
            settings,
            "GOOGLE_OAUTH_CLIENT_SECRET",
            None,
        )
        redirect_uri = getattr(
            settings,
            "GOOGLE_OAUTH_REDIRECT_URI",
            None,
        )

        if not client_id or not client_secret or not redirect_uri:
            raise ImproperlyConfigured(
                "Google OAuth configuration is incomplete."
            )

        return client_id, client_secret, redirect_uri

    @staticmethod
    def _base64url(value):
        return (
            base64.urlsafe_b64encode(value)
            .rstrip(b"=")
            .decode("ascii")
        )

    @classmethod
    def start(cls, user):
        if not user or not user.is_authenticated:
            raise ValidationError(
                "An authenticated user is required."
            )

        client_id, _, redirect_uri = cls._configuration()

        state = secrets.token_urlsafe(48)
        code_verifier = secrets.token_urlsafe(64)

        code_challenge = cls._base64url(
            hashlib.sha256(
                code_verifier.encode("ascii")
            ).digest()
        )

        state_hash = hashlib.sha256(
            state.encode("utf-8")
        ).hexdigest()

        encrypted_verifier = (
            GmailEncryptionService.encrypt_text(code_verifier)
        )

        GmailOAuthState.objects.create(
            user=user,
            state_hash=state_hash,
            code_verifier_encrypted=encrypted_verifier,
            redirect_uri=redirect_uri,
            expires_at=(
                timezone.now()
                + timedelta(minutes=cls.STATE_TTL_MINUTES)
            ),
        )

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }

        return (
            GOOGLE_AUTH_URL
            + "?"
            + urlencode(params)
        )

    @classmethod
    def complete(cls, state, code):
        client_id, client_secret, _ = cls._configuration()

        if not isinstance(state, str) or not state:
            raise ValidationError(
                "OAuth state is missing."
            )

        if not isinstance(code, str) or not code:
            raise ValidationError(
                "Authorization code is missing."
            )

        state_hash = hashlib.sha256(
            state.encode("utf-8")
        ).hexdigest()

        now = timezone.now()

        # Consume the OAuth state exactly once.
        with transaction.atomic():
            try:
                oauth_state = (
                    GmailOAuthState.objects
                    .select_related("user")
                    .get(
                        state_hash=state_hash,
                        consumed_at__isnull=True,
                        expires_at__gt=now,
                    )
                )
            except GmailOAuthState.DoesNotExist:
                raise ValidationError(
                    "OAuth state is invalid, expired, or already used."
                )

            consumed = GmailOAuthState.objects.filter(
                pk=oauth_state.pk,
                consumed_at__isnull=True,
                expires_at__gt=now,
            ).update(
                consumed_at=now
            )

            if consumed != 1:
                raise ValidationError(
                    "OAuth state is invalid, expired, or already used."
                )

            code_verifier = (
                GmailEncryptionService.decrypt_text(
                    oauth_state.code_verifier_encrypted
                )
            )

            user = oauth_state.user
            redirect_uri = oauth_state.redirect_uri

        # Exchange authorization code for Google tokens.
        try:
            token_response = requests.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "code_verifier": code_verifier,
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                },
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ValidationError(
                "Could not communicate with Google's token service."
            )

        if token_response.status_code != 200:
            raise ValidationError(
                "Google rejected the OAuth token exchange. Start again."
            )

        try:
            token_data = token_response.json()
        except ValueError:
            raise ValidationError(
                "Google returned an invalid token response."
            )

        if not isinstance(token_data, dict):
            raise ValidationError(
                "Google returned an invalid token response."
            )

        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")

        if (
            not isinstance(access_token, str)
            or not access_token
            or access_token != access_token.strip()
        ):
            raise ValidationError(
                "Google did not return a valid access token."
            )

        if refresh_token is not None:
            if (
                not isinstance(refresh_token, str)
                or not refresh_token
                or refresh_token != refresh_token.strip()
            ):
                raise ValidationError(
                    "Google returned an invalid refresh token."
                )

        # Retrieve the authenticated Gmail profile.
        try:
            profile_response = requests.get(
                GMAIL_PROFILE_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                },
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ValidationError(
                "Could not retrieve the Gmail account profile."
            )

        if profile_response.status_code != 200:
            raise ValidationError(
                "Could not verify the Gmail account."
            )

        try:
            profile = profile_response.json()
        except ValueError:
            raise ValidationError(
                "Google returned an invalid Gmail profile."
            )

        if not isinstance(profile, dict):
            raise ValidationError(
                "Google returned an invalid Gmail profile."
            )

        profile_history_id = profile.get("historyId")

        if (
            not isinstance(profile_history_id, str)
            or not profile_history_id.isdigit()
        ):
            raise ValidationError(
                "Google returned an invalid Gmail history ID."
            )

        email_address = profile.get("emailAddress")

        if (
            not isinstance(email_address, str)
            or not email_address
            or email_address != email_address.strip()
        ):
            raise ValidationError(
                "Google did not provide a valid Gmail email address."
            )

        try:
            validate_email(email_address)
        except ValidationError as exc:
            raise ValidationError(
                "Google did not provide a valid Gmail email address."
            ) from exc

        # Check whether this user already connected this account.
        existing = GmailConnection.objects.filter(
            user=user,
            email_address=email_address,
        ).first()

        if not refresh_token and not (
            existing and existing.refresh_token_encrypted
        ):
            raise ValidationError(
                "Google did not provide a refresh token. "
                "Reconnect with account consent."
            )

        # Verify that all required Gmail permissions were granted.
        granted_scopes = token_data.get("scope")

        if not isinstance(granted_scopes, str) or not granted_scopes.strip():
            raise ValidationError(
                "Google returned invalid permission information."
            )

        granted_scopes = granted_scopes.split()

        if (
            not granted_scopes
            or any(
                not isinstance(scope, str) or not scope
                for scope in granted_scopes
            )
        ):
            raise ValidationError(
                "Google returned invalid permission information."
            )

        if not set(GMAIL_SCOPES).issubset(set(granted_scopes)):
            raise ValidationError(
                "The required Gmail permissions were not granted."
            )

        defaults = {
            "google_account_id": email_address,
            "granted_scopes": list(granted_scopes),
            "status": GmailConnection.Status.CONNECTED,
        }

        # Encrypt refresh token before storing it.
        if refresh_token:
            if not isinstance(refresh_token, str):
                raise ValidationError(
                    "Google returned an invalid refresh token."
                )

            defaults["refresh_token_encrypted"] = (
                GmailEncryptionService.encrypt_text(
                    refresh_token
                )
            )

        # Save token expiration if Google provided it.
        expires_in = token_data.get("expires_in")

        if expires_in is not None:
            if (
                isinstance(expires_in, bool)
                or not isinstance(expires_in, int)
                or expires_in <= 0
            ):
                raise ValidationError(
                    "Google returned an invalid token expiration."
                )

            if expires_in <= 0:
                raise ValidationError(
                    "Google returned an invalid token expiration."
                )

            defaults["token_expires_at"] = (
                timezone.now()
                + timedelta(seconds=expires_in)
            )

        # Create or update the Gmail connection.
        connection, _ = GmailConnection.objects.update_or_create(
            user=user,
            email_address=email_address,
            defaults=defaults,
        )

        # Preserve an existing synchronization cursor.
        sync_state, created = GmailSyncState.objects.get_or_create(
            connection=connection,
            defaults={
                "last_history_id": profile_history_id,
            },
        )

        # Initialize an existing but empty cursor without overwriting
        # a previously saved synchronization position.
        if not created and not sync_state.last_history_id:
            sync_state.last_history_id = profile_history_id
            sync_state.save(update_fields=[
                "last_history_id",
                "updated_at",
            ])

        return connection
