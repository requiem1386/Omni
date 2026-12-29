
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from toolkit.models import (
    Tool,
    ToolPermission,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)

from toolkit.services.tool_registry import (
    ToolRegistry,
    ToolDefinition,
)

from toolkit.services.execution_engine import (
    ToolExecutionEngine,
    ConfirmationTokenError,
    ToolExecutionError,
)

from toolkit.services.permission_engine import PermissionDenied


User = get_user_model()


class ToolExecutionEngineTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="tool_test_user",
            email="tool_test_user@example.com",
            password="TestPassword123!",
        )

        self.registry = ToolRegistry()
        self.handler_calls = []

        def test_handler(user, input_data):
            self.handler_calls.append(input_data)

            return {
                "message": "Tool executed successfully",
                "received": input_data,
            }

        self.tool = self.registry.register(
            ToolDefinition(
                name="test_tool",
                display_name="Test Tool",
                description="A tool used for automated tests.",
                category="testing",
                risk_level=Tool.RiskLevel.LOW,
                handler=test_handler,
            )
        )

        self.engine = ToolExecutionEngine(
            registry=self.registry
        )

    def grant_permission(self, permission):
        return ToolPermission.objects.create(
            user=self.user,
            tool=self.tool,
            permission=permission,
        )

    def make_high_risk(self):
        self.tool.risk_level = Tool.RiskLevel.HIGH
        self.tool.save(update_fields=["risk_level"])

    def create_confirmation(self, input_data=None):
        self.make_high_risk()

        self.grant_permission(
            ToolPermission.PermissionLevel.ALLOWED
        )

        if input_data is None:
            input_data = {"action": "test"}

        return self.engine.execute(
            user=self.user,
            tool_name="test_tool",
            input_data=input_data,
        )

    def approve_confirmation(self, request):
        return self.engine.decide_confirmation(
            user=self.user,
            confirmation_id=request["confirmation_id"],
            decision="approve",
        )

    # --------------------------------------------------
    # Normal execution
    # --------------------------------------------------

    def test_tool_executes_with_valid_permission(self):
        self.grant_permission(
            ToolPermission.PermissionLevel.ALLOWED
        )

        result = self.engine.execute(
            user=self.user,
            tool_name="test_tool",
            input_data={"value": 123},
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["output"]["received"]["value"],
            123,
        )
        self.assertEqual(len(self.handler_calls), 1)

        log = ToolExecutionLog.objects.get(
            user=self.user,
            tool=self.tool,
        )

        self.assertEqual(
            log.status,
            ToolExecutionLog.Status.SUCCESS,
        )

    def test_tool_is_denied_without_permission(self):
        with self.assertRaises(PermissionDenied):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"value": 123},
            )

        self.assertEqual(len(self.handler_calls), 0)

        self.assertTrue(
            ToolExecutionLog.objects.filter(
                user=self.user,
                tool=self.tool,
                status=ToolExecutionLog.Status.DENIED,
            ).exists()
        )

    def test_disabled_tool_cannot_execute(self):
        self.grant_permission(
            ToolPermission.PermissionLevel.ALLOWED
        )

        self.tool.is_enabled = False
        self.tool.save(update_fields=["is_enabled"])

        with self.assertRaises(PermissionDenied):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
            )

        self.assertEqual(len(self.handler_calls), 0)

    # --------------------------------------------------
    # Confirmation creation
    # --------------------------------------------------

    def test_high_risk_tool_requires_confirmation(self):
        request = self.create_confirmation()

        self.assertEqual(
            request["status"],
            "requires_confirmation",
        )
        self.assertIn("confirmation_token", request)
        self.assertNotIn("token_hash", request)
        self.assertEqual(len(self.handler_calls), 0)

        confirmation = ToolExecutionConfirmation.objects.get(
            user=self.user,
            tool=self.tool,
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

        self.assertNotEqual(
            confirmation.token_hash,
            request["confirmation_token"],
        )

    def test_confirmation_token_alone_cannot_execute(self):
        request = self.create_confirmation()

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"action": "test"},
                confirmation_token=request["confirmation_token"],
            )

        self.assertEqual(len(self.handler_calls), 0)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

    # --------------------------------------------------
    # Explicit approval
    # --------------------------------------------------

    def test_approved_confirmation_executes_once(self):
        input_data = {"action": "test"}
        request = self.create_confirmation(input_data)

        approval = self.approve_confirmation(request)

        self.assertEqual(
            approval["status"],
            ToolExecutionConfirmation.Status.APPROVED,
        )

        result = self.engine.execute(
            user=self.user,
            tool_name="test_tool",
            input_data=input_data,
            confirmation_token=request["confirmation_token"],
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(len(self.handler_calls), 1)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.CONSUMED,
        )

        self.assertIsNotNone(confirmation.consumed_at)

    def test_confirmation_cannot_be_reused(self):
        request = self.create_confirmation()

        self.approve_confirmation(request)

        self.engine.execute(
            user=self.user,
            tool_name="test_tool",
            input_data={"action": "test"},
            confirmation_token=request["confirmation_token"],
        )

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"action": "test"},
                confirmation_token=request["confirmation_token"],
            )

        self.assertEqual(len(self.handler_calls), 1)

    def test_confirmation_cannot_be_approved_twice(self):
        request = self.create_confirmation()

        self.approve_confirmation(request)

        with self.assertRaises(ConfirmationTokenError):
            self.approve_confirmation(request)

        self.assertEqual(len(self.handler_calls), 0)

    # --------------------------------------------------
    # Rejection
    # --------------------------------------------------

    def test_rejected_confirmation_never_executes(self):
        request = self.create_confirmation()

        result = self.engine.decide_confirmation(
            user=self.user,
            confirmation_id=request["confirmation_id"],
            decision="reject",
        )

        self.assertEqual(
            result["status"],
            ToolExecutionConfirmation.Status.REJECTED,
        )

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"action": "test"},
                confirmation_token=request["confirmation_token"],
            )

        self.assertEqual(len(self.handler_calls), 0)

        log = ToolExecutionLog.objects.get(
            user=self.user,
            tool=self.tool,
        )

        self.assertEqual(
            log.status,
            ToolExecutionLog.Status.DENIED,
        )
    def test_revoked_permission_blocks_approved_execution(self):
     request = self.create_confirmation()

     self.approve_confirmation(request)

     ToolPermission.objects.update_or_create(
        user=self.user,
        tool=self.tool,
        defaults={
            "permission": ToolPermission.PermissionLevel.DENIED,
        },
    )

     with self.assertRaises(PermissionDenied):
        self.engine.execute_approved_confirmation(
            user=self.user,
            confirmation_id=request["confirmation_id"],
        )

     self.assertEqual(len(self.handler_calls), 0)

     confirmation = ToolExecutionConfirmation.objects.get(
        pk=request["confirmation_id"]
    )

     self.assertEqual(
        confirmation.status,
        ToolExecutionConfirmation.Status.APPROVED,
    )
    # --------------------------------------------------
    # Ownership and security
    # --------------------------------------------------

    def test_confirmation_cannot_be_used_by_another_user(self):
        request = self.create_confirmation()

        another_user = User.objects.create_user(
            username="another_tool_user",
            email="another_tool_user@example.com",
            password="TestPassword123!",
        )

        ToolPermission.objects.create(
            user=another_user,
            tool=self.tool,
            permission=ToolPermission.PermissionLevel.ALLOWED,
        )

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=another_user,
                tool_name="test_tool",
                input_data={"action": "test"},
                confirmation_token=request["confirmation_token"],
            )

        self.assertEqual(len(self.handler_calls), 0)

    def test_confirmation_cannot_be_decided_by_another_user(self):
        request = self.create_confirmation()

        another_user = User.objects.create_user(
            username="another_decision_user",
            email="another_decision_user@example.com",
            password="TestPassword123!",
        )

        with self.assertRaises(ConfirmationTokenError):
            self.engine.decide_confirmation(
                user=another_user,
                confirmation_id=request["confirmation_id"],
                decision="approve",
            )

        self.assertEqual(len(self.handler_calls), 0)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

    def test_confirmation_cannot_change_input_data(self):
        request = self.create_confirmation(
            {"action": "publish"}
        )

        self.approve_confirmation(request)

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"action": "delete"},
                confirmation_token=request["confirmation_token"],
            )

        self.assertEqual(len(self.handler_calls), 0)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.APPROVED,
        )

    def test_invalid_confirmation_decision_is_rejected(self):
        request = self.create_confirmation()

        with self.assertRaises(ToolExecutionError):
            self.engine.decide_confirmation(
                user=self.user,
                confirmation_id=request["confirmation_id"],
                decision="maybe",
            )

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

    # --------------------------------------------------
    # Expiration
    # --------------------------------------------------

    def test_expired_confirmation_cannot_be_approved(self):
        request = self.create_confirmation()

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        confirmation.expires_at = timezone.now() - timedelta(minutes=1)
        confirmation.save(update_fields=["expires_at"])

        with self.assertRaises(ConfirmationTokenError):
            self.approve_confirmation(request)

        confirmation.refresh_from_db()

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.EXPIRED,
        )

        self.assertEqual(len(self.handler_calls), 0)

    def test_expired_confirmation_cannot_be_executed(self):
        request = self.create_confirmation()

        self.approve_confirmation(request)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=request["confirmation_id"]
        )

        confirmation.expires_at = timezone.now() - timedelta(minutes=1)
        confirmation.save(update_fields=["expires_at"])

        with self.assertRaises(ConfirmationTokenError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data={"action": "test"},
                confirmation_token=request["confirmation_token"],
            )

        confirmation.refresh_from_db()

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.EXPIRED,
        )

        self.assertEqual(len(self.handler_calls), 0)

    # --------------------------------------------------
    # Input validation and unknown tools
    # --------------------------------------------------

    def test_unknown_tool_is_rejected(self):
        with self.assertRaises(ToolExecutionError):
            self.engine.execute(
                user=self.user,
                tool_name="unknown_tool",
            )

        self.assertEqual(len(self.handler_calls), 0)

    def test_invalid_input_is_rejected(self):
        with self.assertRaises(ToolExecutionError):
            self.engine.execute(
                user=self.user,
                tool_name="test_tool",
                input_data=["invalid"],
            )

        self.assertEqual(len(self.handler_calls), 0)
    def test_confirmation_cannot_be_approved_after_permission_revoked(self):
     request = self.create_confirmation()

     ToolPermission.objects.update_or_create(
        user=self.user,
        tool=self.tool,
        defaults={
            "permission": ToolPermission.PermissionLevel.DENIED,
        },
    )

     with self.assertRaises(PermissionDenied):
        self.approve_confirmation(request)

     confirmation = ToolExecutionConfirmation.objects.get(
        pk=request["confirmation_id"]
    )

     self.assertEqual(
        confirmation.status,
        ToolExecutionConfirmation.Status.PENDING,
    )

     self.assertEqual(len(self.handler_calls), 0)