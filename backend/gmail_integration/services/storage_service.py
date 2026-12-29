import json

from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from gmail_integration.models import (
    GmailConnection,
    GmailMessage,
)
from gmail_integration.services.encryption import (
    GmailEncryptionService,
)


class GmailMessageStorageService:
    """
    Secure persistent storage for normalized Gmail messages.

    Private message fields are encrypted before being stored.
    Technical identifiers and processing metadata remain queryable.
    """

    MAX_MESSAGE_ID_LENGTH = 255
    MAX_THREAD_ID_LENGTH = 255
    MAX_HISTORY_ID_LENGTH = 255
    MAX_PAYLOAD_SIZE = 2_000_000

    PRIVATE_FIELDS = (
        "label_ids",
        "snippet",
        "from",
        "to",
        "cc",
        "subject",
        "message_id_header",
        "references",
        "text_body",
        "html_body",
        "plain_text",
        "is_unread",
    )

    @classmethod
    def _validate_connection(cls, connection):
        if not isinstance(connection, GmailConnection):
            raise ValidationError(
                "A valid Gmail connection is required."
            )

        if connection.status != GmailConnection.Status.CONNECTED:
            raise ValidationError(
                "This Gmail connection is not active."
            )

    @classmethod
    def _validate_identifier(cls, value, field_name, max_length):
        if (
            not isinstance(value, str)
            or not value
            or len(value) > max_length
        ):
            raise ValidationError(
                f"Invalid Gmail {field_name}."
            )

        return value

    @classmethod
    def _normalize_message(cls, normalized_message):
        if not isinstance(normalized_message, dict):
            raise ValidationError(
                "A normalized Gmail message dictionary is required."
            )

        message_id = cls._validate_identifier(
            normalized_message.get("id"),
            "message ID",
            cls.MAX_MESSAGE_ID_LENGTH,
        )

        thread_id = cls._validate_identifier(
            normalized_message.get("thread_id"),
            "thread ID",
            cls.MAX_THREAD_ID_LENGTH,
        )

        payload = {}

        for field in cls.PRIVATE_FIELDS:
            value = normalized_message.get(
                field,
                "" if field == "references" else None,
            )

            if field == "label_ids":
                if (
                    not isinstance(value, list)
                    or any(
                        not isinstance(item, str)
                        for item in value
                    )
                ):
                    raise ValidationError(
                        "Gmail message labels are invalid."
                    )

            elif field == "is_unread":
                if not isinstance(value, bool):
                    raise ValidationError(
                        "Gmail unread status is invalid."
                    )

            elif not isinstance(value, str):
                raise ValidationError(
                    f"Gmail message field '{field}' is invalid."
                )

            payload[field] = value

        received_at = normalized_message.get("date")

        if received_at is not None:
            if not isinstance(received_at, datetime):
                raise ValidationError(
                    "Gmail message date is invalid."
                )

            if timezone.is_naive(received_at):
                raise ValidationError(
                    "Gmail message date must be timezone-aware."
                )

        serialized_size = len(
            json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )

        if serialized_size > cls.MAX_PAYLOAD_SIZE:
            raise ValidationError(
                "Gmail message payload exceeds the storage limit."
            )

        return message_id, thread_id, payload, received_at

    @classmethod
    def save_message(
        cls,
        connection,
        normalized_message,
        history_id="",
    ):
        """
        Encrypt and persist one normalized Gmail message.

        Repeated synchronization updates the existing record instead
        of creating duplicates.
        """

        cls._validate_connection(connection)

        if history_id:
            cls._validate_identifier(
                history_id,
                "history ID",
                cls.MAX_HISTORY_ID_LENGTH,
            )
        elif not isinstance(history_id, str):
            raise ValidationError(
                "Gmail history ID must be a string."
            )

        message_id, thread_id, payload, received_at = (
            cls._normalize_message(normalized_message)
        )

        encrypted_payload, digest = (
            GmailEncryptionService.encrypt_json(payload)
        )

        defaults = {
            "thread_id": thread_id,
            "history_id": history_id,
            "encrypted_payload": encrypted_payload,
            "payload_sha256": digest,
            "received_at": received_at,
        }

        lookup = {
            "connection": connection,
            "message_id": message_id,
        }

        try:
            with transaction.atomic():
                message, created = GmailMessage.objects.update_or_create(
                    **lookup,
                    defaults=defaults,
                )
        except IntegrityError:
            # Recover safely from a concurrent insert racing on the
            # unique (connection, message_id) database constraint.
            with transaction.atomic():
                message = GmailMessage.objects.get(**lookup)

                for field, value in defaults.items():
                    setattr(message, field, value)

                message.save(
                    update_fields=[
                        *defaults.keys(),
                        "updated_at",
                    ]
                )

            created = False

        return message, created

    @classmethod
    def get_message(cls, connection, message_id):
        """
        Retrieve one stored message scoped to the supplied connection
        and verify its encrypted payload integrity.
        """

        cls._validate_connection(connection)

        message_id = cls._validate_identifier(
            message_id,
            "message ID",
            cls.MAX_MESSAGE_ID_LENGTH,
        )

        message = GmailMessage.objects.filter(
            connection=connection,
            message_id=message_id,
        ).first()

        if message is None:
            raise ValidationError(
                "The requested stored Gmail message was not found."
            )

        payload = GmailEncryptionService.decrypt_json(
            message.encrypted_payload,
            message.payload_sha256,
        )

        return {
            "id": message.message_id,
            "thread_id": message.thread_id,
            "history_id": message.history_id,
            "date": message.received_at,
            "processing_status": message.processing_status,
            **payload,
        }
