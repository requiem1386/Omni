import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class SandboxJob(models.Model):
    class Mode(models.TextChoices):
        GUIDED = "guided", "Guided"
        AUTONOMOUS = "autonomous", "Autonomous"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        PREPARING = "preparing", "Preparing"
        RUNNING = "running", "Running"
        WAITING_FOR_INPUT = "waiting_for_input", "Waiting for input"
        WAITING_FOR_APPROVAL = "waiting_for_approval", "Waiting for approval"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        TIMED_OUT = "timed_out", "Timed out"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="sandbox_jobs",
    )

    task = models.ForeignKey(
        "tasks.Task",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sandbox_jobs",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sandbox_jobs",
    )

    mode = models.CharField(
        max_length=20,
        choices=Mode.choices,
        default=Mode.GUIDED,
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )

    instruction = models.TextField()
    configuration = models.JSONField(default=dict, blank=True)
    execution_spec = models.JSONField(null=True, blank=True, default=None)
    result = models.JSONField(default=dict, blank=True)

    error_code = models.CharField(max_length=100, blank=True)
    error_message = models.TextField(blank=True)

    timeout_seconds = models.PositiveIntegerField(default=300)
    memory_limit_mb = models.PositiveIntegerField(default=512)
    cpu_limit = models.FloatField(default=1.0)
    pids_limit = models.PositiveIntegerField(default=64)

    queued_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["project", "created_at"]),
            models.Index(fields=["created_by", "status"]),
        ]

    def __str__(self):
        return f"SandboxJob {self.id} ({self.status})"

    @property
    def is_terminal(self):
        return self.status in {
            self.Status.SUCCEEDED,
            self.Status.FAILED,
            self.Status.TIMED_OUT,
            self.Status.CANCELLED,
        }


class TerminalSession(models.Model):
    class Status(models.TextChoices):
        STARTING = "starting", "Starting"
        RUNNING = "running", "Running"
        CLOSED = "closed", "Closed"
        FAILED = "failed", "Failed"
        TIMED_OUT = "timed_out", "Timed out"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="terminal_sessions",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="terminal_sessions",
    )

    device_session = models.ForeignKey(
        "accounts.DeviceSession",
        on_delete=models.CASCADE,
        related_name="terminal_sessions",
    )

    workspace_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )

    container_name = models.CharField(
        max_length=128,
        unique=True,
        null=True,
        blank=True,
    )

    image = models.CharField(
        max_length=255,
        default="omniai-python:3.14",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.STARTING,
        db_index=True,
    )

    memory_limit_mb = models.PositiveIntegerField(default=512)
    cpu_limit = models.FloatField(default=1.0)
    pids_limit = models.PositiveIntegerField(default=64)

    timeout_seconds = models.PositiveIntegerField(default=1800)

    started_at = models.DateTimeField(null=True, blank=True)
    last_activity = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    exit_code = models.IntegerField(null=True, blank=True)
    error_code = models.CharField(max_length=100, blank=True)
    error_message = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["created_by", "status"]),
            models.Index(fields=["project", "status"]),
            models.Index(fields=["status", "expires_at"]),
        ]

    def __str__(self):
        return f"TerminalSession {self.id} ({self.status})"


class WebSocketTicket(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    terminal_session = models.ForeignKey(
        TerminalSession,
        on_delete=models.CASCADE,
        related_name="websocket_tickets",
    )

    token_hash = models.CharField(
        max_length=64,
        unique=True,
    )

    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["terminal_session", "expires_at"]),
        ]

    def __str__(self):
        return f"WebSocketTicket for session {self.terminal_session_id}"
