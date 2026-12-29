import logging

import requests

from django.db import transaction
from django.utils import timezone

from gmail_integration.models import GmailConnection
from gmail_integration.services.encryption import GmailEncryptionService


logger = logging.getLogger(__name__)

GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"


class GmailConnectionService:
    HTTP_TIMEOUT = 10

    @classmethod
    def disconnect(cls, connection):
        """
        Revoke local Gmail access immediately, then attempt Google revocation.

        Historical messages, drafts, and analysis data are preserved.
        Google revocation failure never restores local access.
        """

        refresh_token = None

        with transaction.atomic():
            locked_connection = (
                GmailConnection.objects
                .select_for_update()
                .filter(pk=connection.pk, user=connection.user)
                .first()
            )

            if locked_connection is None:
                return None

            encrypted_token = locked_connection.refresh_token_encrypted

            if encrypted_token:
                try:
                    refresh_token = GmailEncryptionService.decrypt_text(
                        encrypted_token
                    )
                except Exception:
                    logger.warning(
                        "Could not decrypt Gmail refresh token during disconnect."
                    )

            locked_connection.status = GmailConnection.Status.REVOKED
            locked_connection.refresh_token_encrypted = ""
            locked_connection.granted_scopes = []
            locked_connection.token_expires_at = None

            locked_connection.save(
                update_fields=[
                    "status",
                    "refresh_token_encrypted",
                    "granted_scopes",
                    "token_expires_at",
                    "updated_at",
                ]
            )

            # Release any outstanding synchronization lease.
            sync_state = getattr(locked_connection, "sync_state", None)

            if sync_state is not None:
                sync_state.sync_lock_token = ""
                sync_state.sync_lock_expires_at = None
                sync_state.save(
                    update_fields=[
                        "sync_lock_token",
                        "sync_lock_expires_at",
                        "updated_at",
                    ]
                )

        google_status = "not_available"

        if refresh_token:
            try:
                response = requests.post(
                    GOOGLE_REVOKE_URL,
                    data={"token": refresh_token},
                    timeout=cls.HTTP_TIMEOUT,
                    allow_redirects=False,
                )

                if response.status_code == 200:
                    google_status = "revoked"
                elif response.status_code == 400:
                    google_status = "already_revoked"
                else:
                    google_status = "unavailable"
                    logger.warning(
                        "Google token revocation returned HTTP %s.",
                        response.status_code,
                    )

            except requests.RequestException:
                google_status = "unavailable"
                logger.warning(
                    "Google token revocation request failed during disconnect."
                )

        return {
            "success": True,
            "status": GmailConnection.Status.REVOKED,
            "google_revocation": google_status,
            "disconnected_at": timezone.now().isoformat(),
        }
