
import uuid

from django.conf import settings
from django.db import models


class Conversation(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_conversations",
    )

    title = models.CharField(
        max_length=200,
        default="New Conversation",
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(
                fields=["user", "-updated_at"],
                name="ai_conv_user_date_idx",
            ),
            models.Index(
                fields=["user", "is_active"],
                name="ai_conv_user_active_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.title}"


class Message(models.Model):

    class Role(models.TextChoices):
        SYSTEM = "system", "System"
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"
        TOOL = "tool", "Tool"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
    )

    content = models.TextField()

    provider = models.CharField(
        max_length=50,
        blank=True,
        default="",
    )

    model_name = models.CharField(
        max_length=150,
        blank=True,
        default="",
    )

    input_tokens = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    output_tokens = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    latency_ms = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    extra_data = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

        indexes = [
            models.Index(
                fields=["conversation", "created_at"],
                name="ai_msg_conv_date_idx",
            ),
            models.Index(
                fields=["role", "created_at"],
                name="ai_msg_role_date_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.role} - "
            f"{self.conversation_id}"
        )
