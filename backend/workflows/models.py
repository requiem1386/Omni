
import uuid

from django.conf import settings
from django.db import models


class Workflow(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ARCHIVED = "archived", "Archived"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="workflows",
    )

    title = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    goal = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )

    configuration = models.JSONField(
        default=dict,
        blank=True,
    )

    scheduled_at = models.DateTimeField(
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
        ]

    def __str__(self):
        return self.title


class WorkflowStep(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DISABLED = "disabled", "Disabled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.CASCADE,
        related_name="steps",
    )

    name = models.CharField(max_length=150)

    description = models.TextField(blank=True)

    agent_type = models.CharField(max_length=50)

    action = models.CharField(max_length=100)

    instruction = models.TextField()

    input_data = models.JSONField(
        default=dict,
        blank=True,
    )

    depends_on = models.ManyToManyField(
        "self",
        symmetrical=False,
        blank=True,
        related_name="dependent_steps",
    )

    order = models.PositiveIntegerField(default=0)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    requires_confirmation = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "created_at"]
        indexes = [
            models.Index(fields=["workflow", "order"]),
            models.Index(fields=["workflow", "status"]),
        ]

    def __str__(self):
        return f"{self.workflow.title} - {self.name}"


class WorkflowRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        PAUSED = "paused", "Paused"
        AWAITING_CONFIRMATION = (
            "awaiting_confirmation",
            "Awaiting Confirmation",
        )
        NEEDS_USER_INPUT = "needs_user_input", "Needs User Input"
        PARTIALLY_COMPLETED = "partially_completed", "Partially Completed"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.CASCADE,
        related_name="runs",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="workflow_runs",
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    context = models.JSONField(
        default=dict,
        blank=True,
    )

    result = models.JSONField(
        default=dict,
        blank=True,
    )

    error_message = models.TextField(blank=True)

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
            models.Index(fields=["workflow", "status"]),
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.workflow.title} - {self.status}"


class WorkflowExecutionLog(models.Model):
    class Level(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    run = models.ForeignKey(
        WorkflowRun,
        on_delete=models.CASCADE,
        related_name="logs",
    )

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_logs",
    )

    level = models.CharField(
        max_length=10,
        choices=Level.choices,
        default=Level.INFO,
    )

    event = models.CharField(max_length=100)

    message = models.TextField(blank=True)

    metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["run", "created_at"]),
            models.Index(fields=["level", "created_at"]),
        ]

    def __str__(self):
        return f"{self.event} - {self.level}"




class WorkflowStepRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        AWAITING_CONFIRMATION = (
            "awaiting_confirmation",
            "Awaiting Confirmation",
        )
        NEEDS_USER_INPUT = "needs_user_input", "Needs User Input"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        BLOCKED = "blocked", "Blocked"
        SKIPPED = "skipped", "Skipped"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    run = models.ForeignKey(
        WorkflowRun,
        on_delete=models.CASCADE,
        related_name="step_runs",
    )

    step = models.ForeignKey(
        WorkflowStep,
        on_delete=models.PROTECT,
        related_name="step_runs",
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    input_snapshot = models.JSONField(
        default=dict,
        blank=True,
    )

    result = models.JSONField(
        default=dict,
        blank=True,
    )

    error_message = models.TextField(blank=True)

    attempt_count = models.PositiveIntegerField(default=0)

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
        ordering = ["step__order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "step"],
                name="unique_workflow_run_step",
            ),
        ]
        indexes = [
            models.Index(fields=["run", "status"]),
            models.Index(fields=["step", "status"]),
        ]

    def __str__(self):
        return f"{self.step.name} - {self.status}"



class WorkflowSchedule(models.Model):
    class Frequency(models.TextChoices):
        ONCE = "once", "Once"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    workflow = models.ForeignKey(
        Workflow,
        on_delete=models.CASCADE,
        related_name="schedules",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="workflow_schedules",
    )

    name = models.CharField(
        max_length=255,
        blank=True,
    )

    frequency = models.CharField(
        max_length=20,
        choices=Frequency.choices,
    )

    # IANA timezone, for example: Asia/Tehran
    timezone = models.CharField(
        max_length=64,
        default="UTC",
    )

    # Used by ONCE schedules.
    run_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    # Used by recurring schedules.
    local_time = models.TimeField(
        null=True,
        blank=True,
    )

    start_date = models.DateField(
        null=True,
        blank=True,
    )

    end_date = models.DateField(
        null=True,
        blank=True,
    )

    # Python weekday numbers: Monday=0 ... Sunday=6.
    weekdays = models.JSONField(
        default=list,
        blank=True,
    )

    # Used by MONTHLY schedules: 1-31.
    day_of_month = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
    )

    context = models.JSONField(
        default=dict,
        blank=True,
    )

    next_run_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    last_run_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["next_run_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["is_active", "next_run_at"],
                name="wf_sched_active_next_idx",
            ),
            models.Index(
                fields=["user", "is_active"],
                name="wf_sched_user_active_idx",
            ),
            models.Index(
                fields=["workflow", "is_active"],
                name="wf_sched_workflow_active_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.workflow.title} - "
            f"{self.frequency} - "
            f"{self.is_active}"
        )





class WorkflowScheduleExecution(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        DISPATCHING = "dispatching", "Dispatching"
        DISPATCHED = "dispatched", "Dispatched"
        FAILED = "failed", "Failed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    schedule = models.ForeignKey(
        WorkflowSchedule,
        on_delete=models.CASCADE,
        related_name="executions",
    )

    scheduled_for = models.DateTimeField()

    workflow_run = models.OneToOneField(
        WorkflowRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="schedule_execution",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )

    error_message = models.TextField(blank=True)

    # When a dispatcher claims this execution for enqueueing.
    dispatch_started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    dispatched_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-scheduled_for"]
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "scheduled_for"],
                name="unique_workflow_schedule_occurrence",
            ),
        ]
        indexes = [
            models.Index(
                fields=["schedule", "status"],
                name="wf_sched_exec_status_idx",
            ),
            models.Index(
                fields=["status", "created_at"],
                name="wf_sched_exec_created_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.schedule_id} - "
            f"{self.scheduled_for} - "
            f"{self.status}"
        )
