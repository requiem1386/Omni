import base64
import hmac
import re
from email.message import EmailMessage
from email.policy import SMTP

import requests

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from gmail_integration.models import GmailDraft
from gmail_integration.services.draft_service import GmailDraftService
from gmail_integration.services.token_service import GmailTokenService
from gmail_integration.services.storage_service import (
    GmailMessageStorageService,
)


GMAIL_SEND_URL = (
    "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
)


class GmailSendService:
    HTTP_TIMEOUT = 20
    SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"

    @staticmethod
    def _validate_message_id(value):
        if (
            not isinstance(value, str)
            or not re.fullmatch(r"<[^<>\s]+@[^<>\s]+>", value.strip())
        ):
            raise ValidationError(
                "The source email has an invalid Message-ID header."
            )
        return value.strip()

    @classmethod
    def _build_raw_message(cls, payload, sender, reply_headers=None):
        message = EmailMessage(policy=SMTP)
        message["From"] = sender
        message["To"] = ", ".join(payload["to"])

        if payload["cc"]:
            message["Cc"] = ", ".join(payload["cc"])

        if payload["bcc"]:
            message["Bcc"] = ", ".join(payload["bcc"])

        message["Subject"] = payload["subject"]

        if reply_headers:
            in_reply_to = cls._validate_message_id(
                reply_headers.get("in_reply_to")
            )
            references = reply_headers.get("references", "")
            reference_ids = references.split() if references else []

            if any(
                not re.fullmatch(r"<[^<>\s]+@[^<>\s]+>", item)
                for item in reference_ids
            ):
                raise ValidationError(
                    "The source email has invalid References headers."
                )

            if not reference_ids or reference_ids[-1] != in_reply_to:
                reference_ids.append(in_reply_to)

            message["In-Reply-To"] = in_reply_to
            message["References"] = " ".join(reference_ids)

        message.set_content(payload["body"])

        return base64.urlsafe_b64encode(
            message.as_bytes()
        ).decode("ascii").rstrip("=")

    @classmethod
    def send_draft(cls, *, user, draft_id, payload_sha256):
        if not getattr(user, "is_authenticated", False):
            raise ValidationError("Authentication is required.")

        if (
            not isinstance(payload_sha256, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", payload_sha256)
        ):
            raise ValidationError("Invalid draft digest.")

        expired = False

        with transaction.atomic():
            draft = GmailDraftService._get_owned_draft(
                user,
                draft_id,
                lock=True,
            )

            if draft.status != GmailDraft.Status.PENDING_CONFIRMATION:
                raise ValidationError(
                    "Draft is not approved for sending."
                )

            if draft.expires_at and draft.expires_at <= timezone.now():
                draft.status = GmailDraft.Status.EXPIRED
                draft.save(update_fields=["status", "updated_at"])
                expired = True

            if not expired:
                if not hmac.compare_digest(
                    draft.payload_sha256,
                    payload_sha256,
                ):
                    raise ValidationError(
                        "Draft changed after confirmation."
                    )

                connection = draft.connection

                if connection.status != connection.Status.CONNECTED:
                    raise ValidationError(
                        "Gmail connection is unavailable."
                    )

                scopes = connection.granted_scopes or []

                if (
                    not isinstance(scopes, list)
                    or cls.SEND_SCOPE not in scopes
                ):
                    raise ValidationError(
                        "Gmail send permission is unavailable."
                    )

                from gmail_integration.services.encryption import (
                    GmailEncryptionService,
                )

                private_payload = GmailEncryptionService.decrypt_json(
                    draft.encrypted_payload,
                    draft.payload_sha256,
                )

                reply_headers = None

                if draft.source_message_id:
                    source_message = GmailMessageStorageService.get_message(
                        connection,
                        draft.source_message_id,
                    )

                    if source_message.get("thread_id") != draft.thread_id:
                        raise ValidationError(
                            "The source email does not match the reply thread."
                        )

                    reply_headers = {
                        "in_reply_to": source_message.get("message_id_header"),
                        "references": source_message.get("references", ""),
                    }

                raw_message = cls._build_raw_message(
                    private_payload,
                    connection.email_address,
                    reply_headers=reply_headers,
                )

                # Refresh credentials before entering the irreversible state.
                access_token = GmailTokenService.refresh_access_token(
                    connection
                )

                draft.status = GmailDraft.Status.SENDING
                draft.save(update_fields=["status", "updated_at"])

                thread_id = draft.thread_id

        if expired:
            raise ValidationError("Draft has expired.")

        request_body = {"raw": raw_message}

        if thread_id:
            request_body["threadId"] = thread_id

        try:
            response = requests.post(
                GMAIL_SEND_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json=request_body,
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except Exception:
            cls._mark_unknown(draft_id)
            raise ValidationError(
                "Gmail send outcome is unknown. Automatic retry is disabled."
            ) from None

        if response.status_code != 200:
            cls._mark_unknown(draft_id)
            raise ValidationError(
                "Gmail send outcome could not be safely confirmed."
            )

        try:
            result = response.json()
        except Exception:
            cls._mark_unknown(draft_id)
            raise ValidationError(
                "Gmail send outcome is unknown."
            ) from None

        if (
            not isinstance(result, dict)
            or not isinstance(result.get("id"), str)
            or not result["id"]
        ):
            cls._mark_unknown(draft_id)
            raise ValidationError(
                "Gmail send outcome is unknown."
            )

        # A database failure here leaves SENDING in place.
        # Such a draft must never be automatically retried.
        with transaction.atomic():
            sent_draft = GmailDraft.objects.select_for_update().get(
                id=draft_id,
                user=user,
                status=GmailDraft.Status.SENDING,
            )
            sent_draft.status = GmailDraft.Status.SENT
            sent_draft.sent_at = timezone.now()
            sent_draft.save(
                update_fields=["status", "sent_at", "updated_at"]
            )

        return {
            "status": "sent",
            "draft_id": str(draft_id),
            "sent_at": sent_draft.sent_at.isoformat(),
        }

    @staticmethod
    def _mark_unknown(draft_id):
        GmailDraft.objects.filter(
            id=draft_id,
            status=GmailDraft.Status.SENDING,
        ).update(
            status=GmailDraft.Status.SEND_UNKNOWN,
            updated_at=timezone.now(),
        )
