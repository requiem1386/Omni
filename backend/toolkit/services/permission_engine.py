
import logging
from dataclasses import dataclass

from toolkit.models import Tool, ToolPermission

logger = logging.getLogger(__name__)


class PermissionEngineError(Exception):
    """Base exception for permission engine errors."""


class PermissionDenied(PermissionEngineError):
    """Raised when a user does not have permission to use a tool."""


class ConfirmationRequired(PermissionEngineError):
    """Raised when a tool requires explicit user confirmation."""


@dataclass(frozen=True)
class PermissionResult:
    allowed: bool
    requires_confirmation: bool
    reason: str

    def to_dict(self):
        return {
            "allowed": self.allowed,
            "requires_confirmation": self.requires_confirmation,
            "reason": self.reason,
        }


class PermissionEngine:

    MANDATORY_CONFIRMATION_LEVELS = {
        Tool.RiskLevel.HIGH,
        Tool.RiskLevel.CRITICAL,
    }

    @classmethod
    def check(cls, user, tool):

        if user is None or not getattr(user, "is_authenticated", False):
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="Authentication is required.",
            )

        if not isinstance(tool, Tool) or tool.pk is None:
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="Invalid or unsaved tool.",
            )

        if not tool.is_enabled:
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="This tool is currently disabled.",
            )

        permission = ToolPermission.objects.filter(
            user=user,
            tool=tool,
        ).first()

        if permission is None:
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="No permission has been granted for this tool.",
            )

        if permission.permission == ToolPermission.PermissionLevel.DENIED:
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="The user has denied permission for this tool.",
            )

        if permission.permission not in {
            ToolPermission.PermissionLevel.ALLOWED,
            ToolPermission.PermissionLevel.CONFIRMATION,
        }:
            return PermissionResult(
                allowed=False,
                requires_confirmation=False,
                reason="Unknown permission level.",
            )

        requires_confirmation = (
            permission.permission == ToolPermission.PermissionLevel.CONFIRMATION
            or tool.requires_confirmation
            or tool.risk_level in cls.MANDATORY_CONFIRMATION_LEVELS
        )

        if requires_confirmation:
            return PermissionResult(
                allowed=False,
                requires_confirmation=True,
                reason="Explicit user confirmation is required before execution.",
            )

        return PermissionResult(
            allowed=True,
            requires_confirmation=False,
            reason="Permission granted.",
        )

    @classmethod
    def authorize(cls, user, tool):

        result = cls.check(user, tool)

        if result.requires_confirmation:
            raise ConfirmationRequired(result.reason)

        if not result.allowed:
            raise PermissionDenied(result.reason)

        logger.info(
            "Tool permission granted. UserID=%s Tool=%s",
            user.pk,
            tool.name,
        )

        return True
