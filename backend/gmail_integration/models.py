import uuid

from django.conf import settings
from django.db import models


class GmailConnection(models.Model):
    class Status(models.TextChoices):
        CONNECTED = "connected", "Connected"
        REVOKED = "revoked", "Revoked"
        ERROR = "error", "Error"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gmail_connections",
    )

    google_account_id = models.CharField(
        max_length=255,
        blank=True,
    )

    email_address = models.EmailField()

    refresh_token_encrypted = models.TextField(
        blank=True,
    )

    granted_scopes = models.JSONField(
        default=list,
        blank=True,
    )

    token_expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONNECTED,
    )

    connected_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Gmail Connection"
        verbose_name_plural = "Gmail Connections"
        ordering = ["-connected_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "email_address"],
                name="unique_user_gmail_account",
            ),
        ]

    def __str__(self):
        return f"{self.email_address} ({self.status})"


class GmailOAuthState(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gmail_oauth_states",
    )

    code_verifier_encrypted = models.TextField()

    state_hash = models.CharField(
        max_length=64,
        unique=True,
    )

    redirect_uri = models.URLField(
        max_length=500,
    )

    expires_at = models.DateTimeField()

    consumed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        verbose_name = "Gmail OAuth State"
        verbose_name_plural = "Gmail OAuth States"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "expires_at"],
                name="gmail_oauth_user_exp_idx",
            ),
        ]

    def __str__(self):
        return f"Gmail OAuth State - {self.user_id}"


class GmailDraft(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_CONFIRMATION = (
            "pending_confirmation",
            "Pending Confirmation",
        )
        SENDING = "sending", "Sending"
        SEND_UNKNOWN = "send_unknown", "Send Outcome Unknown"
        SENT = "sent", "Sent"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    connection = models.ForeignKey(
        GmailConnection,
        on_delete=models.CASCADE,
        related_name="drafts",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gmail_drafts",
    )

    source_message_id = models.CharField(
        max_length=255,
    )

    thread_id = models.CharField(
        max_length=255,
        blank=True,
    )

    encrypted_payload = models.TextField()

    payload_sha256 = models.CharField(
        max_length=64,
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    sent_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Gmail Draft"
        verbose_name_plural = "Gmail Drafts"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "status"],
                name="gmail_draft_user_status_idx",
            ),
            models.Index(
                fields=["connection", "source_message_id"],
                name="gmail_draft_source_idx",
            ),
        ]

    def __str__(self):
        return f"Gmail Draft {self.id} ({self.status})"


class GmailSyncState(models.Model):
    class InitialSyncStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In Progress"
        RECONCILING = "reconciling", "Reconciling"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    connection = models.OneToOneField(
        GmailConnection,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="sync_state",
    )

    # Gmail History API cursor. Only advance after successful reconciliation.
    last_history_id = models.CharField(
        max_length=255,
        blank=True,
    )

    last_synced_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    # Initial message-list pagination checkpoint.
    next_page_token = models.TextField(
        blank=True,
    )

    initial_sync_status = models.CharField(
        max_length=20,
        choices=InitialSyncStatus.choices,
        default=InitialSyncStatus.PENDING,
        db_index=True,
    )

    initial_sync_started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    initial_sync_completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )
        # Independent pagination checkpoint for Gmail History API.
    history_page_token = models.TextField(
        blank=True,
    )

    # Target cursor is committed only after all history pages succeed.
    pending_history_id = models.CharField(
        max_length=255,
        blank=True,
    )

    # Time-limited lease to prevent concurrent sync workers.
    sync_lock_token = models.CharField(
        max_length=64,
        blank=True,
    )

    sync_lock_expires_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_error = models.TextField(
        blank=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Gmail Sync State"
        verbose_name_plural = "Gmail Sync States"

    def __str__(self):
        return f"Gmail Sync - {self.connection.email_address}"


class GmailMessage(models.Model):
    class ProcessingStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        ANALYZED = "analyzed", "Analyzed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    connection = models.ForeignKey(
        GmailConnection,
        on_delete=models.CASCADE,
        related_name="messages",
    )

    message_id = models.CharField(
        max_length=255,
    )

    thread_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    history_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    encrypted_payload = models.TextField()

    payload_sha256 = models.CharField(
        max_length=64,
    )

    analysis_payload_encrypted = models.TextField(
        blank=True,
        default="",
    )

    analysis_sha256 = models.CharField(
        max_length=64,
        blank=True,
        default="",
    )

    analyzed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    received_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.PENDING,
        db_index=True,
    )

    processing_error = models.TextField(
        blank=True,
        default="",
    )

    synced_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Gmail Message"
        verbose_name_plural = "Gmail Messages"
        ordering = ["-received_at", "-synced_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "message_id"],
                name="gmail_msg_conn_id_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["connection", "processing_status"],
                name="gmail_msg_conn_status_idx",
            ),
            models.Index(
                fields=["connection", "received_at"],
                name="gmail_msg_conn_date_idx",
            ),
        ]

    def __str__(self):
        return f"Gmail Message {self.message_id} ({self.processing_status})"



class GmailAutoReply(models.Model):
    class Status(models.TextChoices):
        PROCESSING = "processing", "Processing"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        NO_REPLY = "no_reply", "No Reply Needed"
        FAILED = "failed", "Failed"
        SEND_UNKNOWN = "send_unknown", "Send Outcome Unknown"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gmail_auto_replies",
    )

    connection = models.ForeignKey(
        GmailConnection,
        on_delete=models.CASCADE,
        related_name="auto_replies",
    )

    source_message = models.ForeignKey(
        GmailMessage,
        on_delete=models.CASCADE,
        related_name="auto_replies",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PROCESSING,
    )

    encrypted_reply = models.TextField(blank=True)
    reply_sha256 = models.CharField(max_length=64, blank=True)
    sent_message_id = models.CharField(max_length=255, blank=True)
    error_detail = models.CharField(max_length=500, blank=True)

    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "source_message"],
                name="unique_gmail_auto_reply_per_message",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "status"],
                name="gmail_ar_user_status_idx",
            ),
        ]

    def __str__(self):
        return f"Auto reply for {self.source_message.message_id} ({self.status})"

