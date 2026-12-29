
from django.db import transaction

from gmail_integration.models import GmailDraft
from toolkit.models import ToolExecutionConfirmation


class GmailConfirmationService:
    """
    Releases a Gmail draft only when its send confirmation
    was rejected or expired, or execution failed before sending.
    """

    @staticmethod
    def release_draft(user, confirmation_id):
        if not getattr(user, "is_authenticated", False):
            return False

        confirmation = (
            ToolExecutionConfirmation.objects
            .select_related("tool", "execution_log")
            .filter(
                user=user,
                id=confirmation_id,
                tool__name="gmail.send_draft",
            )
            .first()
        )

        if confirmation is None:
            return False

        if confirmation.status not in (
            ToolExecutionConfirmation.Status.REJECTED,
            ToolExecutionConfirmation.Status.EXPIRED,
        ):
            return False

        input_data = confirmation.execution_log.input_data
        if not isinstance(input_data, dict):
            return False

        draft_id = input_data.get("draft_id")
        if not draft_id:
            return False

        with transaction.atomic():
            updated = GmailDraft.objects.filter(
                id=draft_id,
                user=user,
                status=GmailDraft.Status.PENDING_CONFIRMATION,
            ).update(
                status=GmailDraft.Status.DRAFT,
            )

        return updated == 1

    @staticmethod
    def release_after_execution_failure(user, confirmation_id):
        """
        A consumed confirmation may be released only if the send
        handler failed before changing the draft to SENDING.
        SENDING and SEND_UNKNOWN are never reset.
        """
        if not getattr(user, "is_authenticated", False):
            return False

        confirmation = (
            ToolExecutionConfirmation.objects
            .select_related("tool", "execution_log")
            .filter(
                user=user,
                id=confirmation_id,
                tool__name="gmail.send_draft",
                status=ToolExecutionConfirmation.Status.CONSUMED,
            )
            .first()
        )

        if confirmation is None:
            return False

        input_data = confirmation.execution_log.input_data
        if not isinstance(input_data, dict):
            return False

        draft_id = input_data.get("draft_id")
        if not draft_id:
            return False

        with transaction.atomic():
            updated = GmailDraft.objects.filter(
                id=draft_id,
                user=user,
                status=GmailDraft.Status.PENDING_CONFIRMATION,
            ).update(
                status=GmailDraft.Status.DRAFT,
            )

        return updated == 1
