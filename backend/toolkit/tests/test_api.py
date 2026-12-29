
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from unittest.mock import patch
from toolkit.models import (
    Tool,
    ToolPermission,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)

from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import ToolDefinition


User = get_user_model()


class ToolkitAPITests(TestCase):

    def setUp(self):
        tool_registry.clear_runtime_handlers()

        self.client = APIClient()

        self.user = User.objects.create_user(
            username="api_test_user",
            email="api_test_user@example.com",
            password="TestPassword123!",
        )

        self.other_user = User.objects.create_user(
            username="api_other_user",
            email="api_other_user@example.com",
            password="TestPassword123!",
        )

        self.handler_calls = []

        def test_handler(user, input_data):
            self.handler_calls.append({
                "user_id": user.pk,
                "input_data": input_data,
            })

            return {
                "message": "API tool executed successfully",
                "received": input_data,
            }

        self.tool = tool_registry.register(
            ToolDefinition(
                name="api_test_tool",
                display_name="API Test Tool",
                description="A tool for API integration tests.",
                category="testing",
                risk_level=Tool.RiskLevel.LOW,
                handler=test_handler,
            )
        )

        self.client.force_authenticate(user=self.user)

    def tearDown(self):
        tool_registry.clear_runtime_handlers()
        super().tearDown()

    def grant_permission(self, user=None, permission=None):
        if user is None:
            user = self.user

        if permission is None:
            permission = ToolPermission.PermissionLevel.ALLOWED

        return ToolPermission.objects.create(
            user=user,
            tool=self.tool,
            permission=permission,
        )

    # --------------------------------------------------
    # Authentication
    # --------------------------------------------------

    def test_unauthenticated_user_cannot_access_tools(self):
        self.client.force_authenticate(user=None)

        response = self.client.get("/api/tools/")

        self.assertEqual(response.status_code, 401)

    # --------------------------------------------------
    # Tool listing
    # --------------------------------------------------

    def test_user_can_list_enabled_tools(self):
        response = self.client.get("/api/tools/")

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            any(
                item["name"] == "api_test_tool"
                for item in response.data
            )
        )

    def test_disabled_tools_are_not_listed(self):
        self.tool.is_enabled = False
        self.tool.save(update_fields=["is_enabled"])

        response = self.client.get("/api/tools/")

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            any(
                item["name"] == "api_test_tool"
                for item in response.data
            )
        )

    # --------------------------------------------------
    # Permissions
    # --------------------------------------------------

    def test_user_can_only_see_own_permissions(self):
        self.grant_permission(self.user)

        self.grant_permission(
            user=self.other_user,
            permission=ToolPermission.PermissionLevel.DENIED,
        )

        response = self.client.get(
            "/api/tools/permissions/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(len(response.data), 1)

        self.assertEqual(
            response.data[0]["permission"],
            ToolPermission.PermissionLevel.ALLOWED,
        )

    # --------------------------------------------------
    # Tool execution
    # --------------------------------------------------

    def test_execution_without_permission_is_denied(self):
        response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"value": 123},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(len(self.handler_calls), 0)

    def test_user_can_execute_tool_with_permission(self):
        self.grant_permission()

        response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"value": 123},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "success")

        self.assertEqual(len(self.handler_calls), 1)

        self.assertEqual(
            self.handler_calls[0]["user_id"],
            self.user.pk,
        )

    
    
    @patch(
        "toolkit.services.builtin_tools.LLMRouter.generate_cloud",
        return_value="Generated test content.",
    )
    def test_builtin_content_tool_is_initialized_by_direct_api(
        self,
        mock_generate,
    ):
        from toolkit.services.bootstrap import initialize_builtin_tools

        # Create the built-in tool in the database.
        initialize_builtin_tools()

        tool = Tool.objects.get(name="content.generate")

        # Explicitly grant permission to the test user.
        ToolPermission.objects.create(
            user=self.user,
            tool=tool,
            permission=ToolPermission.PermissionLevel.ALLOWED,
        )

        # Simulate a fresh process with no runtime handlers.
        tool_registry.clear_runtime_handlers()

        response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "content.generate",
                "input_data": {
                    "prompt": "Write a short test article.",
                    "content_type": "article",
                    "tone": "professional",
                    "language": "English",
                    "length": "short",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "success")

        self.assertTrue(
            tool_registry.get_handler("content.generate")
        )

        mock_generate.assert_called_once()

    

    # --------------------------------------------------
    # Confirmation workflow
    # --------------------------------------------------

    def test_high_risk_execution_requires_confirmation(self):
        self.tool.risk_level = Tool.RiskLevel.HIGH
        self.tool.save(update_fields=["risk_level"])

        self.grant_permission()

        response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"action": "publish"},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 202)

        self.assertEqual(
            response.data["status"],
            "requires_confirmation",
        )

        self.assertIn(
            "confirmation_token",
            response.data,
        )

        self.assertEqual(len(self.handler_calls), 0)

    def test_approved_confirmation_can_execute_through_api(self):
        self.tool.risk_level = Tool.RiskLevel.HIGH
        self.tool.save(update_fields=["risk_level"])

        self.grant_permission()

        input_data = {"action": "publish"}

        initial_response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": input_data,
            },
            format="json",
        )

        self.assertEqual(initial_response.status_code, 202)

        confirmation_id = initial_response.data["confirmation_id"]
        confirmation_token = initial_response.data["confirmation_token"]

        approval_response = self.client.post(
            f"/api/tools/confirmations/{confirmation_id}/decision/",
            {
                "decision": "approve",
            },
            format="json",
        )

        self.assertEqual(approval_response.status_code, 200)

        self.assertEqual(
            approval_response.data["status"],
            ToolExecutionConfirmation.Status.APPROVED,
        )

        execution_response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": input_data,
                "confirmation_token": confirmation_token,
            },
            format="json",
        )

        self.assertEqual(execution_response.status_code, 200)
        self.assertEqual(execution_response.data["status"], "success")

        self.assertEqual(len(self.handler_calls), 1)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=confirmation_id
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.CONSUMED,
        )

    def test_another_user_cannot_approve_confirmation(self):
        self.tool.risk_level = Tool.RiskLevel.HIGH
        self.tool.save(update_fields=["risk_level"])

        self.grant_permission()

        initial_response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"action": "publish"},
            },
            format="json",
        )

        confirmation_id = initial_response.data["confirmation_id"]

        self.client.force_authenticate(user=self.other_user)

        response = self.client.post(
            f"/api/tools/confirmations/{confirmation_id}/decision/",
            {
                "decision": "approve",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        confirmation = ToolExecutionConfirmation.objects.get(
            pk=confirmation_id
        )

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.PENDING,
        )

        self.assertEqual(len(self.handler_calls), 0)

    # --------------------------------------------------
    # Confirmation listing
    # --------------------------------------------------

    def test_user_can_only_see_own_confirmations(self):
        self.tool.risk_level = Tool.RiskLevel.HIGH
        self.tool.save(update_fields=["risk_level"])

        self.grant_permission()

        response = self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"action": "publish"},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 202)

        own_confirmation_id = response.data["confirmation_id"]

        self.client.force_authenticate(user=self.other_user)

        list_response = self.client.get(
            "/api/tools/confirmations/"
        )

        self.assertEqual(list_response.status_code, 200)

        returned_ids = [
            item["id"]
            for item in list_response.data
        ]

        self.assertNotIn(
            own_confirmation_id,
            returned_ids,
        )

    # --------------------------------------------------
    # Execution history
    # --------------------------------------------------

    def test_user_can_only_see_own_execution_history(self):
        self.grant_permission()

        self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"value": 123},
            },
            format="json",
        )

        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(
            "/api/tools/executions/"
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(len(response.data), 0)

    def test_execution_history_does_not_expose_input_or_output(self):
        self.grant_permission()

        self.client.post(
            "/api/tools/execute/",
            {
                "tool_name": "api_test_tool",
                "input_data": {"secret": "private-value"},
            },
            format="json",
        )

        response = self.client.get(
            "/api/tools/executions/"
        )

        self.assertEqual(response.status_code, 200)

        item = response.data[0]

        self.assertNotIn("input_data", item)
        self.assertNotIn("output_data", item)


class ToolPermissionSettingsAPITests(TestCase):

    def setUp(self):
     self.client = APIClient()

     self.user = User.objects.create_user(
        username="permission_settings_user",
        email="permission_settings_user@example.com",
        password="TestPassword123!",
    )

     self.other_user = User.objects.create_user(
         username="permission_settings_other",
        email="permission_settings_other@example.com",
        password="TestPassword123!",
    )

     self.tool = Tool.objects.create(
        name="permission_settings_test",
        display_name="Permission Settings Test",
        description="Test tool",
        category="testing",
        risk_level=Tool.RiskLevel.LOW,
        is_enabled=True,
    )

     self.client.force_authenticate(user=self.user)

    def test_settings_list_shows_default_denied(self):
        response = self.client.get(
            "/api/tools/permissions/settings/"
        )

        self.assertEqual(response.status_code, 200)

        item = next(
            item for item in response.data
            if item["name"] == self.tool.name
        )

        self.assertEqual(
            item["permission"],
            ToolPermission.PermissionLevel.DENIED,
        )

        self.assertFalse(
            ToolPermission.objects.filter(
                user=self.user,
                tool=self.tool,
            ).exists()
        )

    def test_user_can_set_allowed_permission(self):
        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "allowed"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["permission"],
            "allowed",
        )

    def test_user_can_set_confirmation_permission(self):
        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "confirmation"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["permission"],
            "confirmation",
        )

    def test_user_can_set_denied_permission(self):
        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "allowed"},
            format="json",
        )

        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "denied"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["permission"],
            "denied",
        )

    def test_user_cannot_change_another_users_permission(self):
        ToolPermission.objects.create(
            user=self.other_user,
            tool=self.tool,
            permission=ToolPermission.PermissionLevel.DENIED,
        )

        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "allowed"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        other_permission = ToolPermission.objects.get(
            user=self.other_user,
            tool=self.tool,
        )

        self.assertEqual(
            other_permission.permission,
            "denied",
        )

    def test_invalid_permission_is_rejected(self):
        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "automatic_unlimited"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_disabled_tool_cannot_be_configured(self):
        self.tool.is_enabled = False
        self.tool.save(update_fields=["is_enabled"])

        response = self.client.patch(
            f"/api/tools/permissions/settings/{self.tool.pk}/",
            {"permission": "allowed"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_settings_require_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(
            "/api/tools/permissions/settings/"
        )

        self.assertEqual(response.status_code, 401)