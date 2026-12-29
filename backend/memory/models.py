
import uuid

from django.conf import settings
from django.db import models


class Memory(models.Model):

    class MemoryType(models.TextChoices):
        FACT = "fact", "Fact"
        PREFERENCE = "preference", "Preference"
        GOAL = "goal", "Goal"
        PROJECT = "project", "Project"
        INSTRUCTION = "instruction", "Instruction"

    class Source(models.TextChoices):
        USER = "user", "User"
        CONVERSATION = "conversation", "Conversation"
        AGENT = "agent", "Agent"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memories",
    )

    title = models.CharField(max_length=200)

    content = models.TextField()

    embedding = models.JSONField(
        null=True,
        blank=True,
        default=None,
    )

    memory_type = models.CharField(
        max_length=30,
        choices=MemoryType.choices,
        default=MemoryType.FACT,
    )

    category = models.CharField(
        max_length=100,
        blank=True,
    )

    source = models.CharField(
        max_length=30,
        choices=Source.choices,
        default=Source.USER,
    )

    confidence = models.FloatField(default=1.0)

    importance = models.PositiveSmallIntegerField(default=3)

    is_active = models.BooleanField(default=True)

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_accessed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    access_count = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Memory"
        verbose_name_plural = "Memories"
        ordering = ["-importance", "-created_at"]

        indexes = [
            models.Index(
                fields=["user", "is_active"],
                name="memory_user_active_idx",
            ),
            models.Index(
                fields=["user", "memory_type"],
                name="memory_user_type_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.title}"


class MemoryVersion(models.Model):

    class Action(models.TextChoices):
        UPDATE = "update", "Update"
        RESTORE = "restore", "Restore"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    memory = models.ForeignKey(
        Memory,
        on_delete=models.CASCADE,
        related_name="versions",
    )

    title = models.CharField(max_length=200)

    content = models.TextField()

    memory_type = models.CharField(max_length=30)

    category = models.CharField(
        max_length=100,
        blank=True,
    )

    source = models.CharField(max_length=30)

    confidence = models.FloatField()

    importance = models.PositiveSmallIntegerField()

    is_active = models.BooleanField(default=True)

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    action = models.CharField(
        max_length=20,
        choices=Action.choices,
        default=Action.UPDATE,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Memory Version"
        verbose_name_plural = "Memory Versions"
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["memory", "-created_at"],
                name="memory_version_date_idx",
            ),
        ]

    def __str__(self):
        return f"{self.memory_id} - {self.action}"


class MemoryPreference(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memory_preference",
    )

    auto_capture_enabled = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return (
            f"{self.user.username} - "
            f"Auto Capture: {self.auto_capture_enabled}"
        )
