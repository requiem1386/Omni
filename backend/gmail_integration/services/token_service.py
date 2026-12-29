
import requests

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils import timezone

from gmail_integration.models import GmailConnection
from gmail_integration.services.encryption import (
    GmailEncryptionService,
)


GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


class GmailTokenService:
    """
    Securely refresh Gmail access tokens.

    Security rules:
    - Refresh tokens are stored encrypted.
    - Access tokens are never persisted in the database.
    - Invalid/revoked Google grants revoke the connection.
    - Temporary network errors do not revoke the connection.
    """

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

        if (
            not isinstance(client_id, str)
            or not client_id.strip()
            or not isinstance(client_secret, str)
            or not client_secret.strip()
        ):
            raise ImproperlyConfigured(
                "Google OAuth configuration is incomplete."
            )

        return client_id.strip(), client_secret.strip()

    @classmethod
    def refresh_access_token(cls, connection):
        if not isinstance(connection, GmailConnection):
            raise ValidationError(
                "A valid Gmail connection is required."
            )

        # Read the latest connection state from the database.
        current = GmailConnection.objects.filter(
            pk=connection.pk,
            user_id=connection.user_id,
            status=GmailConnection.Status.CONNECTED,
        ).first()

        if current is None:
            raise ValidationError(
                "This Gmail connection is not active."
            )

        encrypted_token = current.refresh_token_encrypted

        if not isinstance(encrypted_token, str) or not encrypted_token.strip():
            raise ValidationError(
                "No refresh token is available. Reconnect Gmail."
            )

        client_id, client_secret = cls._configuration()

        try:
            refresh_token = GmailEncryptionService.decrypt_text(
                encrypted_token
            )
        except Exception as exc:
            raise ValidationError(
                "Could not decrypt the Gmail refresh token."
            ) from exc

        if not isinstance(refresh_token, str) or not refresh_token:
            raise ValidationError(
                "The stored Gmail refresh token is invalid."
            )

        try:
            response = requests.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise ValidationError(
                "Could not communicate with Google's token service."
            ) from exc

        if response.status_code != 200:
            try:
                error_data = response.json()
            except (ValueError, TypeError):
                error_data = {}

            if (
                isinstance(error_data, dict)
                and error_data.get("error") == "invalid_grant"
            ):
                GmailConnection.objects.filter(
                    pk=current.pk,
                    status=GmailConnection.Status.CONNECTED,
                    refresh_token_encrypted=encrypted_token,
                ).update(
                    status=GmailConnection.Status.REVOKED,
                    updated_at=timezone.now(),
                )

                raise ValidationError(
                    "Gmail authorization has expired or been revoked. "
                    "Reconnect the account."
                )

            raise ValidationError(
                "Google rejected the token refresh request."
            )

        try:
            token_data = response.json()
        except (ValueError, TypeError) as exc:
            raise ValidationError(
                "Google returned an invalid token response."
            ) from exc

        if not isinstance(token_data, dict):
            raise ValidationError(
                "Google returned an invalid token response."
            )

        access_token = token_data.get("access_token")

        if (
            not isinstance(access_token, str)
            or not access_token
            or access_token != access_token.strip()
        ):
            raise ValidationError(
                "Google returned an invalid access token."
            )

        expires_in = token_data.get("expires_in")

        if (
            isinstance(expires_in, bool)
            or not isinstance(expires_in, int)
            or expires_in <= 0
        ):
            raise ValidationError(
                "Google returned an invalid token expiration."
            )

        expires_at = timezone.now() + timedelta(seconds=expires_in)

        # Do not overwrite a connection that was disconnected meanwhile.
        updated = GmailConnection.objects.filter(
            pk=current.pk,
            status=GmailConnection.Status.CONNECTED,
            refresh_token_encrypted=encrypted_token,
        ).update(
            token_expires_at=expires_at,
            updated_at=timezone.now(),
        )

        if updated != 1:
            raise ValidationError(
                "Gmail connection was disconnected during token refresh."
            )

        return access_token



