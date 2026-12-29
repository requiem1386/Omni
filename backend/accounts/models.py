import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(
        unique=True,
        verbose_name="Email Address"
    )
    display_name = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Display Name"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        ordering = ["-created_at"]

    def __str__(self):
        return self.username


class DeviceSession(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="device_sessions"
    )
    session_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )
    device_name = models.CharField(max_length=150)
    device_type = models.CharField(max_length=50, default="unknown")
    browser = models.CharField(max_length=100, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Device Session"
        verbose_name_plural = "Device Sessions"
        ordering = ["-last_activity"]

    def __str__(self):
        return f"{self.user.username} - {self.device_name}"


class PasswordResetOTP(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="password_reset_otps"
    )
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    last_sent_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    consumed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    reset_token_hash = models.CharField(max_length=128, blank=True)
    reset_token_expires_at = models.DateTimeField(null=True, blank=True)
    reset_token_used = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Password Reset OTP"
        verbose_name_plural = "Password Reset OTPs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="pwd_otp_user_created_idx"
            ),
            models.Index(
                fields=["expires_at"],
                name="pwd_otp_expires_idx"
            ),
        ]

    def __str__(self):
        return f"Password reset OTP for user ID {self.user_id}"
