
import uuid

from django.conf import settings
from django.db import models


class Task(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"

        AWAITING_CONFIRMATION = (
            "awaiting_confirmation",
            "Awaiting Confirmation",
        )

        NEEDS_USER_INPUT = (
            "needs_user_input",
            "Needs User Input",
        )

        PARTIALLY_COMPLETED = (
            "partially_completed",
            "Partially Completed",
        )

        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class AgentType(models.TextChoices):
        GENERAL = "general", "General Assistant"
        RESEARCH = "research", "Research Agent"
        CODING = "coding", "Coding Agent"
        CONTENT = "content", "Content Creation Agent"
        CREATIVE_STUDIO = "creative_studio", "Creative Studio"
        SOCIAL_MEDIA = "social_media", "Social Media Agent"
        DATA_ANALYSIS = "data_analysis", "Data Analysis Agent"
        FILE_MANAGEMENT = "file_management", "File Management Agent"
        AUTOMATION = "automation", "Automation Agent"
        BROWSER = "browser", "Browser Agent"
        COMMUNICATION = "communication", "Communication Agent"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tasks",
    )

    title = models.CharField(max_length=255)

    description = models.TextField()

    agent_type = models.CharField(
        max_length=50,
        choices=AgentType.choices,
        default=AgentType.GENERAL,
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
    )

    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )

    result = models.TextField(
        blank=True,
        default="",
    )

    error_message = models.TextField(
        blank=True,
        default="",
    )

    # Internal execution checkpoint.
    # Stores the validated plan and completed/pending step reports.
    # Raw confirmation tokens must never be stored here.
    execution_checkpoint = models.JSONField(
        default=dict,
        blank=True,
    )

    scheduled_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["status", "priority"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"

