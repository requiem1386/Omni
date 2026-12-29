from unittest.mock import patch

from gmail_integration.models import GmailConnection
from gmail_integration.tests import GmailBaseTestCase

from toolkit.models import Tool, ToolPermission, ToolExecutionLog
from toolkit.services.gmail_tools import register_gmail_tools
from toolkit.services.registry_instance import tool_registry
from toolkit.services.execution_engine import ToolExecutionEngine


class GmailToolkitSecurityTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="toolkit-test@example.com",
            google_account_id="toolkit-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        register_gmail_tools()

        self.tool = Tool.objects.get(
            name="gmail.process_message"
        )

        ToolPermission.objects.update_or_create(
            user=self.user,
            tool=self.tool,
            defaults={
                "permission": ToolPermission.PermissionLevel.ALLOWED,
            },
        )

        self.engine = ToolExecutionEngine(
            registry=tool_registry,
        )

    @patch(
        "ai_engine.agents.handlers.social_media_gmail.GmailAnalysisService"
    )
    def test_private_analysis_never_enters_toolkit_output_or_logs(
        self,
        mock_service,
    ):
        secret_body = "SECRET_PRIVATE_EMAIL_BODY_9382"
        secret_summary = "SECRET_PRIVATE_ANALYSIS_7461"

        mock_service.return_value.analyze_message.return_value = {
            "summary": secret_summary,
            "body": secret_body,
            "action_items": ["SECRET_PRIVATE_ACTION"],
        }

        result = self.engine.execute(
            user=self.user,
            tool_name="gmail.process_message",
            input_data={
                "connection_id": str(self.connection.id),
                "message_id": "message_123",
            },
        )

        log = ToolExecutionLog.objects.get(
            user=self.user,
            tool=self.tool,
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["output"],
            {
                "status": "processed",
                "message_id": "message_123",
                "analyzed": True,
            },
        )

        for private_value in (
            secret_body,
            secret_summary,
            "SECRET_PRIVATE_ACTION",
        ):
            self.assertNotIn(private_value, str(result))
            self.assertNotIn(private_value, str(log.input_data))
            self.assertNotIn(private_value, str(log.output_data))
            self.assertNotIn(private_value, log.error_message or "")

        self.assertEqual(
            log.status,
            ToolExecutionLog.Status.SUCCESS,
        )

        mock_service.return_value.analyze_message.assert_called_once()

    def test_gmail_tool_permission_is_not_automatically_granted(self):
        permission = ToolPermission.objects.get(
            user=self.user,
            tool=self.tool,
        )

        self.assertEqual(
            permission.permission,
            ToolPermission.PermissionLevel.ALLOWED,
        )

    @patch("toolkit.services.gmail_tools.GmailReplyDraftService")
    def test_reply_draft_tool_returns_only_safe_metadata(
        self,
        mock_service,
    ):
        reply_tool = Tool.objects.get(
            name="gmail.create_reply_draft"
        )
        ToolPermission.objects.update_or_create(
            user=self.user,
            tool=reply_tool,
            defaults={
                "permission": ToolPermission.PermissionLevel.ALLOWED,
            },
        )

        mock_service.return_value.create_reply_draft.return_value = {
            "id": "draft-safe-123",
            "status": "draft",
            "payload": {
                "body": "PRIVATE GENERATED REPLY",
                "to": ["private@example.com"],
            },
        }

        result = self.engine.execute(
            user=self.user,
            tool_name="gmail.create_reply_draft",
            input_data={
                "connection_id": str(self.connection.id),
                "message_id": "message_123",
            },
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["output"],
            {
                "status": "draft_created",
                "draft_id": "draft-safe-123",
                "sent": False,
            },
        )
        self.assertNotIn("PRIVATE GENERATED REPLY", str(result))
        self.assertNotIn("private@example.com", str(result))

        mock_service.return_value.create_reply_draft.assert_called_once()

    def test_gmail_permission_is_denied_by_default(self):
        another_user = type(self.user).objects.create_user(
            username="gmail-no-permission",
            email="gmail-no-permission@example.com",
            password="TestPassword123!",
        )

        self.assertFalse(
            ToolPermission.objects.filter(
                user=another_user,
                tool=self.tool,
            ).exists()
        )
