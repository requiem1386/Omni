import hashlib
import hmac
import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError


class GmailEncryptionService:
    """
    Encryption utilities for Gmail credentials and private drafts.
    Uses a dedicated Fernet key, separate from Django SECRET_KEY.
    """

    @staticmethod
    def _fernet():
        key = getattr(settings, "GMAIL_TOKEN_ENCRYPTION_KEY", None)

        if not key:
            raise ImproperlyConfigured(
                "GMAIL_TOKEN_ENCRYPTION_KEY is not configured."
            )

        try:
            return Fernet(key.encode("ascii"))
        except (ValueError, TypeError, UnicodeEncodeError) as exc:
            raise ImproperlyConfigured(
                "GMAIL_TOKEN_ENCRYPTION_KEY is invalid."
            ) from exc

    @classmethod
    def encrypt_text(cls, value):
        if not isinstance(value, str) or not value:
            raise ValidationError("Value must be a non-empty string.")

        return cls._fernet().encrypt(
            value.encode("utf-8")
        ).decode("ascii")

    @classmethod
    def decrypt_text(cls, encrypted_value):
        if not isinstance(encrypted_value, str) or not encrypted_value:
            raise ValidationError("Encrypted value is required.")

        try:
            decrypted = cls._fernet().decrypt(
                encrypted_value.encode("ascii")
            )
            return decrypted.decode("utf-8")
        except (InvalidToken, ValueError, UnicodeEncodeError) as exc:
            raise ValidationError(
                "Encrypted data is invalid or has been modified."
            ) from exc

    @classmethod
    def encrypt_json(cls, payload):
        if not isinstance(payload, dict):
            raise ValidationError("Payload must be a dictionary.")

        serialized = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

        encrypted = cls.encrypt_text(serialized)
        digest = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        return encrypted, digest

    @classmethod
    def decrypt_json(cls, encrypted_value, expected_digest):
        if not isinstance(expected_digest, str) or len(expected_digest) != 64:
            raise ValidationError("Invalid payload digest.")

        serialized = cls.decrypt_text(encrypted_value)

        actual_digest = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        if not hmac.compare_digest(actual_digest, expected_digest):
            raise ValidationError(
                "Draft integrity verification failed."
            )

        try:
            payload = json.loads(serialized)
        except json.JSONDecodeError as exc:
            raise ValidationError("Invalid encrypted JSON payload.") from exc

        if not isinstance(payload, dict):
            raise ValidationError("Draft payload must be a dictionary.")

        return payload



