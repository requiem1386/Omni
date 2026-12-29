import hashlib
import hmac
import logging
import secrets
import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from toolkit.models import (
    Tool,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)

from toolkit.services.permission_engine import (
    PermissionEngine,
    PermissionDenied,
)

from toolkit.services.tool_registry import (
    ToolRegistry,
    ToolRegistryError,
    ToolNotFound,
)

logger = logging.getLogger(__name__)


class ToolExecutionError(Exception):
    pass


class ConfirmationTokenError(ToolExecutionError):
    pass


class ToolExecutionEngine:

    CONFIRMATION_TTL_MINUTES = 5

    def __init__(self, registry=None, permission_engine=None):
        self.registry = registry or ToolRegistry()
        self.permission_engine = permission_engine or PermissionEngine

    def execute(
     self,
     user,
     tool_name,
     input_data=None,
     confirmation_token=None,
     force_confirmation=False,
):
        if not getattr(user, "is_authenticated", False):
            raise PermissionDenied("Authentication is required.")

        if input_data is None:
            input_data = {}

        if not isinstance(input_data, dict):
            raise ToolExecutionError(
                "Tool input must be a dictionary."
            )

        if len(input_data) > 100:
            raise ToolExecutionError("Too many input fields.")

        try:
            tool = self.registry.get(tool_name)
        except ToolNotFound as exc:
            raise ToolExecutionError(
                "Requested tool was not found."
            ) from exc

        permission_result = self.permission_engine.check(
            user=user,
            tool=tool,
        )

        if (
            not permission_result.allowed
            and not permission_result.requires_confirmation
        ):
            self._create_log(
                user=user,
                tool=tool,
                status=ToolExecutionLog.Status.DENIED,
                input_data=input_data,
                error_message=permission_result.reason,
            )
            raise PermissionDenied(permission_result.reason)

        confirmation_required = (
            permission_result.requires_confirmation
            or force_confirmation is True
        )

        if confirmation_required:
            if not confirmation_token:
                reason = (
                    permission_result.reason
                    if permission_result.requires_confirmation
                    else "This workflow step requires explicit user confirmation."
                )
                return self._request_confirmation(
                    user=user,
                    tool=tool,
                    input_data=input_data,
                    reason=reason,
                )

            confirmation = self._consume_confirmation(
                user=user,
                tool=tool,
                input_data=input_data,
                token=confirmation_token,
            )

            log = confirmation.execution_log

        else:
            if confirmation_token:
                raise ConfirmationTokenError(
                    "This operation does not require a confirmation token."
                )

            log = self._create_log(
                user=user,
                tool=tool,
                status=ToolExecutionLog.Status.PENDING,
                input_data=input_data,
            )

        return self._run_handler(
            user=user,
            tool=tool,
            input_data=input_data,
            log=log,
        )

    def _request_confirmation(
        self,
        user,
        tool,
        input_data,
        reason,
    ):
        raw_token = secrets.token_urlsafe(32)
        token_hash = self._hash_token(raw_token)

        expires_at = timezone.now() + timedelta(
            minutes=self.CONFIRMATION_TTL_MINUTES
        )

        with transaction.atomic():
            log = self._create_log(
                user=user,
                tool=tool,
                status=ToolExecutionLog.Status.REQUIRES_CONFIRMATION,
                input_data=input_data,
            )

            confirmation = ToolExecutionConfirmation.objects.create(
                user=user,
                tool=tool,
                execution_log=log,
                token_hash=token_hash,
                expires_at=expires_at,
            )

        logger.info(
            "Tool confirmation requested. UserID=%s Tool=%s",
            user.pk,
            tool.name,
        )

        return {
            "status": "requires_confirmation",
            "tool": tool.name,
            "confirmation_id": str(confirmation.pk),
            "confirmation_token": raw_token,
            "expires_at": expires_at.isoformat(),
            "message": reason,
        }

    def decide_confirmation(
        self,
        user,
        confirmation_id,
        decision,
    ):
        """
        Explicitly approve or reject a pending tool execution.
        """

        if not getattr(user, "is_authenticated", False):
            raise PermissionDenied("Authentication is required.")

        if decision not in ("approve", "reject"):
            raise ToolExecutionError(
                "Decision must be 'approve' or 'reject'."
            )

        expired = False

        with transaction.atomic():
            try:
                confirmation = (
                    ToolExecutionConfirmation.objects
                    .select_for_update()
                    .select_related("execution_log", "tool")
                    .get(
                        id=confirmation_id,
                        user=user,
                    )
                )
            except (
                ToolExecutionConfirmation.DoesNotExist,
                ValueError,
                TypeError,
            ) as exc:
                raise ConfirmationTokenError(
                    "Confirmation request was not found."
                ) from exc

            if confirmation.status != ToolExecutionConfirmation.Status.PENDING:
                raise ConfirmationTokenError(
                    "This confirmation request is no longer pending."
                )

            now = timezone.now()

            if confirmation.expires_at <= now:
                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    status=ToolExecutionConfirmation.Status.PENDING,
                    expires_at__lte=now,
                ).update(
                    status=ToolExecutionConfirmation.Status.EXPIRED,
                    decided_at=now,
                )

                if updated == 1:
                    log = confirmation.execution_log
                    log.status = ToolExecutionLog.Status.DENIED
                    log.error_message = "ConfirmationExpired"
                    log.save(
                        update_fields=["status", "error_message"]
                    )

                expired = True

            else:
                if decision == "approve":
                    permission_result = self.permission_engine.check(
                         user=user,
                         tool=confirmation.tool,
                    )
                    if (
                        not permission_result.allowed
                        and not permission_result.requires_confirmation
                    ):
                        raise PermissionDenied(permission_result.reason)
                    new_status = ToolExecutionConfirmation.Status.APPROVED
                    error_message = ""
                else:
                    new_status = ToolExecutionConfirmation.Status.REJECTED
                    error_message = "RejectedByUser"

                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    status=ToolExecutionConfirmation.Status.PENDING,
                    expires_at__gt=now,
                ).update(
                    status=new_status,
                    decided_at=now,
                )

                if updated != 1:
                    raise ConfirmationTokenError(
                        "Confirmation request is no longer valid."
                    )

                if decision == "reject":
                    log = confirmation.execution_log
                    log.status = ToolExecutionLog.Status.DENIED
                    log.error_message = error_message
                    log.save(
                        update_fields=["status", "error_message"]
                    )

        if expired:
            raise ConfirmationTokenError(
                "Confirmation request has expired."
            )

        logger.info(
            "Tool confirmation decided. UserID=%s Tool=%s Decision=%s",
            user.pk,
            confirmation.tool.name,
            decision,
        )

        return {
            "status": new_status,
            "confirmation_id": str(confirmation.pk),
            "tool": confirmation.tool.name,
            "message": (
                "Execution approved. The tool can now be executed."
                if decision == "approve"
                else "Execution rejected. The tool will not run."
            ),
        }

    def execute_approved_confirmation(
        self,
        user,
        confirmation_id,
    ):
        """
        Execute a previously approved confirmation.

        This method is intended for server-side task resumption.
        It does not require the raw confirmation token because
        approval is already recorded in the database.

        Security guarantees:
        - Authentication is required.
        - Confirmation is scoped to its owner.
        - Only APPROVED confirmations can execute.
        - Expired confirmations cannot execute.
        - Tool must still be enabled.
        - User permission is checked again.
        - Original input is loaded from the database.
        - Confirmation can only be consumed once.
        """

        if not getattr(user, "is_authenticated", False):
            raise PermissionDenied("Authentication is required.")

        expired = False

        with transaction.atomic():
            try:
                confirmation = (
                    ToolExecutionConfirmation.objects
                    .select_for_update()
                    .select_related("execution_log", "tool")
                    .get(
                        pk=confirmation_id,
                        user=user,
                    )
                )

            except (
                ToolExecutionConfirmation.DoesNotExist,
                ValueError,
                TypeError,
            ) as exc:
                raise ConfirmationTokenError(
                    "Confirmation request was not found."
                ) from exc

            if confirmation.status != ToolExecutionConfirmation.Status.APPROVED:
                raise ConfirmationTokenError(
                    "Confirmation must be approved before execution."
                )

            now = timezone.now()

            if confirmation.expires_at <= now:
                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    user=user,
                    status=ToolExecutionConfirmation.Status.APPROVED,
                    expires_at__lte=now,
                ).update(
                    status=ToolExecutionConfirmation.Status.EXPIRED,
                )

                if updated == 1:
                    log = confirmation.execution_log
                    log.status = ToolExecutionLog.Status.DENIED
                    log.error_message = "ConfirmationExpired"
                    log.save(
                        update_fields=["status", "error_message"]
                    )

                expired = True

            else:
                tool = confirmation.tool

                # Ensure the tool is still enabled.
                if not tool.is_enabled:
                    raise PermissionDenied(
                        "This tool is currently disabled."
                    )

                # Recheck the user's current permission.
                permission_result = self.permission_engine.check(
                    user=user,
                    tool=tool,
                )

                if (
                    not permission_result.allowed
                    and not permission_result.requires_confirmation
                ):
                    raise PermissionDenied(
                        permission_result.reason
                    )

                # Load the original input from the server-side log.
                input_data = confirmation.execution_log.input_data

                if not isinstance(input_data, dict):
                    raise ToolExecutionError(
                        "Stored tool input is invalid."
                    )

                if len(input_data) > 100:
                    raise ToolExecutionError(
                        "Stored tool input contains too many fields."
                    )

                # Atomically consume the approval.
                # Conditional update prevents a second execution.
                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    user=user,
                    status=ToolExecutionConfirmation.Status.APPROVED,
                    expires_at__gt=now,
                ).update(
                    status=ToolExecutionConfirmation.Status.CONSUMED,
                    consumed_at=now,
                )

                if updated != 1:
                    raise ConfirmationTokenError(
                        "Confirmation is no longer valid or has already been used."
                    )

                log = confirmation.execution_log
                log.status = ToolExecutionLog.Status.PENDING
                log.error_message = ""

                log.save(
                    update_fields=[
                        "status",
                        "error_message",
                    ]
                )

        if expired:
            raise ConfirmationTokenError(
                "Confirmation has expired."
            )

        logger.info(
            "Approved tool confirmation consumed. UserID=%s Tool=%s",
            user.pk,
            confirmation.tool.name,
        )

        # Execute outside the transaction.
        # The confirmation has already been consumed and cannot
        # be used for a second execution.
        return self._run_handler(
            user=user,
            tool=confirmation.tool,
            input_data=input_data,
            log=log,
        )

    def _consume_confirmation(
        self,
        user,
        tool,
        input_data,
        token,
    ):
        if not isinstance(token, str) or not token:
            raise ConfirmationTokenError(
                "Invalid confirmation token."
            )

        token_hash = self._hash_token(token)
        now = timezone.now()
        expired = False

        with transaction.atomic():
            try:
                confirmation = (
                    ToolExecutionConfirmation.objects
                    .select_for_update()
                    .select_related("execution_log")
                    .get(
                        user=user,
                        tool=tool,
                        token_hash=token_hash,
                    )
                )
            except ToolExecutionConfirmation.DoesNotExist as exc:
                raise ConfirmationTokenError(
                    "Invalid confirmation token."
                ) from exc

            if confirmation.status == ToolExecutionConfirmation.Status.PENDING:
                if confirmation.expires_at <= now:
                    updated = ToolExecutionConfirmation.objects.filter(
                        pk=confirmation.pk,
                        status=ToolExecutionConfirmation.Status.PENDING,
                    ).update(
                        status=ToolExecutionConfirmation.Status.EXPIRED,
                        decided_at=now,
                    )

                    if updated == 1:
                        log = confirmation.execution_log
                        log.status = ToolExecutionLog.Status.DENIED
                        log.error_message = "ConfirmationExpired"
                        log.save(
                            update_fields=["status", "error_message"]
                        )

                    expired = True

                else:
                    raise ConfirmationTokenError(
                        "Confirmation must be explicitly approved first."
                    )

            elif confirmation.status != ToolExecutionConfirmation.Status.APPROVED:
                raise ConfirmationTokenError(
                    "This confirmation has already been used or revoked."
                )

            elif confirmation.expires_at <= now:
                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    status=ToolExecutionConfirmation.Status.APPROVED,
                ).update(
                    status=ToolExecutionConfirmation.Status.EXPIRED,
                )

                if updated == 1:
                    log = confirmation.execution_log
                    log.status = ToolExecutionLog.Status.DENIED
                    log.error_message = "ConfirmationExpired"
                    log.save(
                        update_fields=["status", "error_message"]
                    )

                expired = True

            else:
                if confirmation.execution_log.input_data != input_data:
                    raise ConfirmationTokenError(
                        "Confirmation does not match the requested operation."
                    )

                if not hmac.compare_digest(
                    confirmation.token_hash,
                    token_hash,
                ):
                    raise ConfirmationTokenError(
                        "Invalid confirmation token."
                    )

                updated = ToolExecutionConfirmation.objects.filter(
                    pk=confirmation.pk,
                    status=ToolExecutionConfirmation.Status.APPROVED,
                    expires_at__gt=now,
                ).update(
                    status=ToolExecutionConfirmation.Status.CONSUMED,
                    consumed_at=now,
                )

                if updated != 1:
                    raise ConfirmationTokenError(
                        "Confirmation is no longer valid."
                    )

                log = confirmation.execution_log
                log.status = ToolExecutionLog.Status.PENDING
                log.save(update_fields=["status"])

        if expired:
            raise ConfirmationTokenError(
                "Confirmation has expired."
            )

        return confirmation

    def _run_handler(self, user, tool, input_data, log):
        try:
            handler = self.registry.get_handler(tool.name)

        except ToolRegistryError as exc:
            log.status = ToolExecutionLog.Status.FAILED
            log.error_message = "HandlerUnavailable"
            log.save(
                update_fields=["status", "error_message"]
            )

            raise ToolExecutionError(
                "Tool handler is unavailable."
            ) from exc

        start_time = time.perf_counter()

        try:
            output = handler(
                user=user,
                input_data=input_data,
            )

            if not isinstance(output, dict):
                raise ToolExecutionError(
                    "Tool handler must return a dictionary."
                )

            elapsed_ms = int(
                (time.perf_counter() - start_time) * 1000
            )

            log.status = ToolExecutionLog.Status.SUCCESS
            log.output_data = output
            log.execution_time_ms = elapsed_ms

            log.save(
                update_fields=[
                    "status",
                    "output_data",
                    "execution_time_ms",
                ]
            )

            logger.info(
                "Tool execution succeeded. Tool=%s UserID=%s",
                tool.name,
                user.pk,
            )

            return {
                "status": "success",
                "tool": tool.name,
                "output": output,
                "execution_time_ms": elapsed_ms,
            }

        except Exception as exc:
            elapsed_ms = int(
                (time.perf_counter() - start_time) * 1000
            )

            log.status = ToolExecutionLog.Status.FAILED
            log.error_message = type(exc).__name__
            log.execution_time_ms = elapsed_ms

            log.save(
                update_fields=[
                    "status",
                    "error_message",
                    "execution_time_ms",
                ]
            )

            logger.exception(
                "Tool execution failed. Tool=%s ErrorType=%s",
                tool.name,
                type(exc).__name__,
            )

            if isinstance(exc, ToolExecutionError):
                raise

            raise ToolExecutionError(
                "Tool execution failed."
            ) from exc

    @staticmethod
    def _hash_token(token):
        return hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _create_log(
        user,
        tool,
        status,
        input_data,
        error_message="",
    ):
        return ToolExecutionLog.objects.create(
            user=user,
            tool=tool,
            status=status,
            input_data=input_data,
            error_message=error_message,
        )
