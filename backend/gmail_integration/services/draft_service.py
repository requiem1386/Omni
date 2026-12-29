import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailDraft,
    GmailMessage,
)
from gmail_integration.services.encryption import GmailEncryptionService


class GmailDraftService:
    DEFAULT_TTL_HOURS = 72
    MAX_TTL_HOURS = 720
    MAX_BODY_LENGTH = 100000
    MAX_SUBJECT_LENGTH = 998
    ALLOWED_FIELDS = {"to", "cc", "bcc", "subject", "body"}

    @classmethod
    def _validate_payload(cls, payload):
        if not isinstance(payload, dict):
            raise ValidationError("Draft payload must be an object.")

        if set(payload) - cls.ALLOWED_FIELDS:
            raise ValidationError("Draft contains unsupported fields.")

        normalized = {
            "to": payload.get("to", []),
            "cc": payload.get("cc", []),
            "bcc": payload.get("bcc", []),
            "subject": payload.get("subject", ""),
            "body": payload.get("body", ""),
        }

        for field in ("to", "cc", "bcc"):
            addresses = normalized[field]

            if isinstance(addresses, str):
                addresses = [addresses]

            if not isinstance(addresses, list) or len(addresses) > 100:
                raise ValidationError(f"Invalid {field} recipients.")

            cleaned = []
            for address in addresses:
                if not isinstance(address, str):
                    raise ValidationError(f"Invalid {field} recipient.")
                address = address.strip()
                validate_email(address)
                cleaned.append(address)

            normalized[field] = cleaned

        if not isinstance(normalized["subject"], str):
            raise ValidationError("Subject must be text.")

        if len(normalized["subject"]) > cls.MAX_SUBJECT_LENGTH:
            raise ValidationError("Subject is too long.")

        if not isinstance(normalized["body"], str) or not normalized["body"].strip():
            raise ValidationError("Draft body cannot be empty.")

        if len(normalized["body"]) > cls.MAX_BODY_LENGTH:
            raise ValidationError("Draft body is too long.")

        if not normalized["to"]:
            raise ValidationError("At least one recipient is required.")

        return normalized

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
            raise ValidationError("Gmail connection is unavailable.") from None

    @staticmethod
    def _get_owned_draft(user, draft_id, *, lock=False):
        if not getattr(user, "is_authenticated", False):
            raise ValidationError("Authentication is required.")

        queryset = GmailDraft.objects.select_related("connection")
        if lock:
            queryset = queryset.select_for_update()

        try:
            return queryset.get(id=draft_id, user=user)
        except (
            GmailDraft.DoesNotExist,
            ValueError,
            TypeError,
        ):
            raise ValidationError("Draft is unavailable.") from None

    @staticmethod
    def _expire_if_needed(draft):
        if (
            draft.status == GmailDraft.Status.DRAFT
            and draft.expires_at
            and draft.expires_at <= timezone.now()
        ):
            draft.status = GmailDraft.Status.EXPIRED
            draft.save(update_fields=["status", "updated_at"])
            return True
        return False

    @staticmethod
    def _serialize(draft, payload=None):
        return {
            "id": str(draft.id),
            "status": draft.status,
            "source_message_id": draft.source_message_id,
            "thread_id": draft.thread_id,
            "payload": payload,
            "expires_at": (
                draft.expires_at.isoformat()
                if draft.expires_at else None
            ),
            "created_at": draft.created_at.isoformat(),
            "updated_at": draft.updated_at.isoformat(),
        }

    @classmethod
    @transaction.atomic
    def create_draft(
        cls,
        *,
        user,
        connection_id,
        source_message_id=None,
        payload,
        ttl_hours=DEFAULT_TTL_HOURS,
    ):
        connection = cls._get_connection(user, connection_id)

        if source_message_id is not None:
            if (
                not isinstance(source_message_id, str)
                or not source_message_id.strip()
                or len(source_message_id) > 255
            ):
                raise ValidationError("Invalid source message ID.")

            source_message_id = source_message_id.strip()
            source = GmailMessage.objects.filter(
                connection=connection,
                message_id=source_message_id,
            ).only("thread_id").first()

            if source is None:
                raise ValidationError("Source message is unavailable.")

            thread_id = source.thread_id or ""
        else:
            source_message_id = ""
            thread_id = ""

        if (
            isinstance(ttl_hours, bool)
            or not isinstance(ttl_hours, int)
            or not 1 <= ttl_hours <= cls.MAX_TTL_HOURS
        ):
            raise ValidationError("Invalid draft expiration period.")

        clean_payload = cls._validate_payload(payload)
        encrypted, digest = GmailEncryptionService.encrypt_json(
            clean_payload
        )

        draft = GmailDraft.objects.create(
            connection=connection,
            user=user,
            source_message_id=source_message_id,
            thread_id=thread_id,
            encrypted_payload=encrypted,
            payload_sha256=digest,
            expires_at=timezone.now() + timedelta(hours=ttl_hours),
        )

        return cls._serialize(draft, clean_payload)
    @classmethod
    def get_draft(cls, *, user, draft_id):
        expired = False
        result = None

        with transaction.atomic():
            draft = cls._get_owned_draft(user, draft_id, lock=True)

            if cls._expire_if_needed(draft):
                expired = True
            elif draft.status != GmailDraft.Status.DRAFT:
                raise ValidationError("Draft is not editable.")
            else:
                payload = GmailEncryptionService.decrypt_json(
                    draft.encrypted_payload,
                    draft.payload_sha256,
                )
                result = cls._serialize(draft, payload)

        if expired:
            raise ValidationError("Draft has expired.")
        return result

    @classmethod
    def update_draft(cls, *, user, draft_id, payload):
        expired = False
        result = None

        with transaction.atomic():
            draft = cls._get_owned_draft(user, draft_id, lock=True)

            if cls._expire_if_needed(draft):
                expired = True
            elif draft.status != GmailDraft.Status.DRAFT:
                raise ValidationError("Draft is not editable.")
            else:
                clean_payload = cls._validate_payload(payload)
                encrypted, digest = GmailEncryptionService.encrypt_json(
                    clean_payload
                )
                draft.encrypted_payload = encrypted
                draft.payload_sha256 = digest
                draft.save(update_fields=[
                    "encrypted_payload",
                    "payload_sha256",
                    "updated_at",
                ])
                result = cls._serialize(draft, clean_payload)

        if expired:
            raise ValidationError("Draft has expired.")
        return result

    @classmethod
    def cancel_draft(cls, *, user, draft_id):
        expired = False
        result = None

        with transaction.atomic():
            draft = cls._get_owned_draft(user, draft_id, lock=True)

            if cls._expire_if_needed(draft):
                expired = True
            elif draft.status != GmailDraft.Status.DRAFT:
                raise ValidationError("Draft cannot be cancelled.")
            else:
                draft.status = GmailDraft.Status.CANCELLED
                draft.save(update_fields=["status", "updated_at"])
                result = cls._serialize(draft)

        if expired:
            raise ValidationError("Draft has expired.")
        return result

    @classmethod
    def list_drafts(
        cls,
        *,
        user,
        connection_id=None,
        status=None,
        limit=50,
    ):
        if not getattr(user, "is_authenticated", False):
            raise ValidationError("Authentication is required.")

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise ValidationError("Invalid draft limit.")

        queryset = GmailDraft.objects.filter(
            user=user,
        ).select_related("connection")

        if connection_id:
            try:
                parsed_connection_id = uuid.UUID(str(connection_id))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError("Invalid connection ID.") from None

            queryset = queryset.filter(
                connection_id=parsed_connection_id,
            )

        if status:
            valid_statuses = {
                value for value, _ in GmailDraft.Status.choices
            }
            if status not in valid_statuses:
                raise ValidationError("Invalid draft status.")

            queryset = queryset.filter(status=status)

        drafts = list(queryset.order_by("-created_at")[:limit])

        # Never decrypt draft payloads in list responses.
        return {
            "count": len(drafts),
            "drafts": [
                cls._serialize(draft)
                for draft in drafts
            ],
        }

    @classmethod
    def expire_stale_drafts(cls, *, batch_size=500):
        if (
            isinstance(batch_size, bool)
            or not isinstance(batch_size, int)
            or not 1 <= batch_size <= 5000
        ):
            raise ValidationError("Invalid batch size.")

        now = timezone.now()
        return GmailDraft.objects.filter(
            status=GmailDraft.Status.DRAFT,
            expires_at__isnull=False,
            expires_at__lte=now,
        ).order_by("expires_at").filter(
            id__in=list(
                GmailDraft.objects.filter(
                    status=GmailDraft.Status.DRAFT,
                    expires_at__isnull=False,
                    expires_at__lte=now,
                ).order_by("expires_at").values_list(
                    "id", flat=True
                )[:batch_size]
            )
        ).update(
            status=GmailDraft.Status.EXPIRED,
            updated_at=now,
        )
