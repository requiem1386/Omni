import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from accounts.models import PasswordResetOTP


class PasswordResetOTPService:
    OTP_EXPIRY_MINUTES = 5
    RESET_TOKEN_EXPIRY_MINUTES = 10
    RESEND_COOLDOWN_SECONDS = 60
    MAX_ATTEMPTS = 5

    @staticmethod
    def _hash(value):
        return hashlib.sha256(
            f"{settings.SECRET_KEY}:{value}".encode()
        ).hexdigest()

    @classmethod
    def request_otp(cls, user):
        now = timezone.now()

        latest = PasswordResetOTP.objects.filter(
            user=user
        ).order_by("-created_at").first()

        if latest:
            elapsed = (now - latest.last_sent_at).total_seconds()

            if elapsed < cls.RESEND_COOLDOWN_SECONDS:
                return False

        code = f"{secrets.randbelow(1_000_000):06d}"

        PasswordResetOTP.objects.filter(
            user=user,
            consumed_at__isnull=True,
        ).update(consumed_at=now)

        otp = PasswordResetOTP.objects.create(
            user=user,
            code_hash=cls._hash(code),
            last_sent_at=now,
            expires_at=now + timedelta(
                minutes=cls.OTP_EXPIRY_MINUTES
            ),
            max_attempts=cls.MAX_ATTEMPTS,
        )

        try:
            send_mail(
                subject="OmniAI Password Reset Code",
                message=(
                    f"Your OmniAI password reset code is: {code}\n\n"
                    "This code expires in 5 minutes.\n"
                    "If you did not request this, please ignore this email."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )
        except Exception:
            otp.delete()
            raise

        return True

    @classmethod
    def verify_otp(cls, user, code):
        now = timezone.now()

        otp = PasswordResetOTP.objects.filter(
            user=user,
            consumed_at__isnull=True,
            expires_at__gt=now,
        ).order_by("-created_at").first()

        if not otp or otp.attempts >= otp.max_attempts:
            return None

        if not secrets.compare_digest(
            otp.code_hash,
            cls._hash(code),
        ):
            otp.attempts += 1
            otp.save(update_fields=["attempts"])
            return None

        otp.consumed_at = now
        otp.verified_at = now
        otp.save(update_fields=["consumed_at", "verified_at"])

        return otp

    @classmethod
    def issue_reset_token(cls, otp):
        now = timezone.now()
        raw_token = secrets.token_urlsafe(32)

        otp.reset_token_hash = cls._hash(raw_token)
        otp.reset_token_expires_at = now + timedelta(
            minutes=cls.RESET_TOKEN_EXPIRY_MINUTES
        )
        otp.reset_token_used = False

        otp.save(update_fields=[
            "reset_token_hash",
            "reset_token_expires_at",
            "reset_token_used",
        ])

        return raw_token

    @classmethod
    def find_valid_reset_token(cls, raw_token):
        if not raw_token:
            return None

        token_hash = cls._hash(raw_token)
        now = timezone.now()

        otp = PasswordResetOTP.objects.filter(
            reset_token_hash=token_hash,
            reset_token_used=False,
            reset_token_expires_at__gt=now,
            verified_at__isnull=False,
        ).select_related("user").first()

        return otp
