from django.core.exceptions import ValidationError

from gmail_integration.models import GmailConnection
from gmail_integration.services.analysis_service import (
    GmailAnalysisService,
)


class SocialMediaGmailHandler:
    """
    Private Gmail processing service.

    This handler is intentionally not an AgentCore handler.
    It must be invoked through a private backend/API boundary.
    """

    @staticmethod
    def _get_connection(user, connection_id):
        if not getattr(user, "is_authenticated", False):
            raise ValidationError("Authentication is required.")

        try:
            return GmailConnection.objects.get(
                id=connection_id,
                user=user,
                status=GmailConnection.Status.CONNECTED,
            )
        except (
            GmailConnection.DoesNotExist,
            ValueError,
            TypeError,
        ):
            raise ValidationError(
                "The Gmail connection is unavailable."
            ) from None

    @classmethod
    def process_message(
        cls,
        *,
        user,
        connection_id,
        message_id,
    ):
        connection = cls._get_connection(
            user,
            connection_id,
        )

        # Analysis is persisted encrypted by GmailAnalysisService.
        # Its plaintext result is deliberately discarded here.
        GmailAnalysisService().analyze_message(
            connection,
            message_id,
        )

        return {
            "status": "processed",
            "message_id": message_id,
            "analyzed": True,
        }
