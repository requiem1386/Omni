
import uuid

from django.conf import settings
from django.db import models


class Tool(models.Model):

    class RiskLevel(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    name = models.CharField(
        max_length=100,
        unique=True
    )

    display_name = models.CharField(
        max_length=150
    )

    description = models.TextField()

    category = models.CharField(
        max_length=100,
        db_index=True
    )

    risk_level = models.CharField(
        max_length=20,
        choices=RiskLevel.choices,
        default=RiskLevel.LOW
    )

    is_enabled = models.BooleanField(default=True)

    requires_confirmation = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "name"]
        indexes = [
            models.Index(fields=["category", "is_enabled"]),
            models.Index(fields=["risk_level", "is_enabled"]),
        ]

    def __str__(self):
        return f"{self.display_name} ({self.name})"


class ToolPermission(models.Model):

    class PermissionLevel(models.TextChoices):
        DENIED = "denied", "Denied"
        ALLOWED = "allowed", "Allowed"
        CONFIRMATION = "confirmation", "Requires Confirmation"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tool_permissions"
    )

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="permissions"
    )

    permission = models.CharField(
        max_length=20,
        choices=PermissionLevel.choices,
        default=PermissionLevel.DENIED
    )

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "tool"],
                name="unique_user_tool_permission"
            )
        ]

    def __str__(self):
        return f"{self.user_id} - {self.tool.name}: {self.permission}"


class ToolExecutionLog(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"
        DENIED = "denied", "Denied"
        REQUIRES_CONFIRMATION = "requires_confirmation", "Requires Confirmation"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tool_execution_logs"
    )

    tool = models.ForeignKey(
        Tool,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_logs"
    )

    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING
    )

    input_data = models.JSONField(default=dict)

    output_data = models.JSONField(default=dict)

    error_message = models.TextField(blank=True)

    execution_time_ms = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.tool_id} - {self.status}"


class ToolExecutionConfirmation(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        CONSUMED = "consumed", "Consumed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tool_confirmations"
    )

    tool = models.ForeignKey(
        Tool,
        on_delete=models.CASCADE,
        related_name="confirmations"
    )

    execution_log = models.OneToOneField(
        ToolExecutionLog,
        on_delete=models.CASCADE,
        related_name="confirmation"
    )

    token_hash = models.CharField(
        max_length=64,
        unique=True
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    expires_at = models.DateTimeField()

    decided_at = models.DateTimeField(
        null=True,
        blank=True
    )

    consumed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["status", "expires_at"]),
        ]

    def __str__(self):
        return f"{self.tool.name} - {self.status}"
    


def creative_media_upload_path(instance, filename):
    """
    Generate a server-controlled storage path.
    Never use a client-provided filename.
    """
    extension = ".jpg" if instance.media_type == "image" else ".mp4"
    return (
        f"creative_studio/{instance.user_id}/"
        f"{instance.pk}{extension}"
    )


class CreativeMediaAsset(models.Model):

    class MediaType(models.TextChoices):
        IMAGE = "image", "Image"
        VIDEO = "video", "Video"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="creative_media_assets",
    )

    media_type = models.CharField(
        max_length=10,
        choices=MediaType.choices,
        db_index=True,
    )

    file = models.FileField(
        upload_to=creative_media_upload_path,
        max_length=500,
    )

    prompt = models.TextField(blank=True)

    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=150)

    mime_type = models.CharField(max_length=100)
    file_size = models.PositiveBigIntegerField()

    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    duration = models.FloatField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "media_type", "-created_at"],
                name="creative_media_user_type_idx",
            ),
            models.Index(
                fields=["user", "-created_at"],
                name="creative_media_user_date_idx",
            ),
        ]

    def __str__(self):
        return f"{self.media_type} - {self.user_id} - {self.pk}"

    def delete(self, *args, **kwargs):
        if self.file:
            self.file.delete(save=False)
        return super().delete(*args, **kwargs)

def creative_document_upload_path(instance, filename):
    extension = ".docx" if instance.document_type == "docx" else ".pdf"
    return f"creative_documents/{instance.user_id}/{instance.pk}{extension}"


class CreativeDocumentAsset(models.Model):

    class DocumentType(models.TextChoices):
        DOCX = "docx", "Word Document"
        PDF = "pdf", "PDF Document"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="creative_document_assets",
    )

    file = models.FileField(
        upload_to=creative_document_upload_path,
        max_length=500,
    )

    title = models.CharField(max_length=250)
    document_type = models.CharField(
        max_length=10,
        choices=DocumentType.choices,
        db_index=True,
    )

    prompt = models.TextField(blank=True)
    provider = models.CharField(max_length=50, default="internal")
    model = models.CharField(max_length=150, blank=True)
    mime_type = models.CharField(max_length=100)
    file_size = models.PositiveBigIntegerField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "document_type", "-created_at"],
                name="creative_doc_user_type_idx",
            ),
            models.Index(
                fields=["user", "-created_at"],
                name="creative_doc_user_date_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.user_id}"

    def delete(self, *args, **kwargs):
        if self.file:
            self.file.delete(save=False)
        return super().delete(*args, **kwargs)

