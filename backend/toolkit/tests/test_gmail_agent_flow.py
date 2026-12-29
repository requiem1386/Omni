from types import SimpleNamespace

from django.test import SimpleTestCase

from ai_engine.agents.action_contracts import get_action_contract
from ai_engine.agents.core import AgentCore
from toolkit.services.agent_adapter import AgentToolkitAdapter


class GmailAgentFlowTests(SimpleTestCase):

    def setUp(self):
        self.adapter = AgentToolkitAdapter(execution_engine=object())

    def test_create_reply_draft_contract_does_not_send_or_require_confirmation(self):
        contract = get_action_contract(
            "social_media",
            "gmail.create_reply_draft",
        )

        self.assertIsNotNone(contract)
        self.assertEqual(contract.execution_mode, "tool")
        self.assertEqual(
            contract.tool_name,
            "gmail.create_reply_draft",
        )
        self.assertFalse(contract.requires_confirmation)

    def test_adapter_maps_reply_draft_action(self):
        self.assertEqual(
            self.adapter.resolve_tool(
                "social_media",
                "gmail.create_reply_draft",
            ),
            "gmail.create_reply_draft",
        )

    def test_adapter_passes_only_reply_draft_identifiers(self):
        step = SimpleNamespace(
            input_data={
                "connection_id": "connection-123",
                "message_id": "message-123",
                "body": "PRIVATE EMAIL CONTENT",
                "recipient": "private@example.com",
            }
        )

        result = self.adapter._build_tool_input(
            step,
            "gmail.create_reply_draft",
        )

        self.assertEqual(
            result,
            {
                "connection_id": "connection-123",
                "message_id": "message-123",
            },
        )

    def test_reply_draft_result_is_sanitized(self):
        step = SimpleNamespace(agent_type="social_media")
        contract = SimpleNamespace(
            execution_mode="tool",
            tool_name="gmail.create_reply_draft",
        )

        result = {
            "status": "success",
            "tool": "gmail.create_reply_draft",
            "output": {
                "status": "draft_created",
                "draft_id": "draft-123",
                "sent": False,
                "body": "PRIVATE GENERATED REPLY",
                "recipient": "private@example.com",
                "payload": {"secret": "PRIVATE DATA"},
            },
        }

        safe = AgentCore._sanitize_gmail_tool_result(
            step,
            result,
            contract,
        )

        self.assertEqual(
            safe["output"],
            {
                "status": "draft_created",
                "draft_id": "draft-123",
                "sent": False,
            },
        )
        self.assertNotIn("PRIVATE GENERATED REPLY", str(safe))
        self.assertNotIn("private@example.com", str(safe))
        self.assertNotIn("PRIVATE DATA", str(safe))

    def test_send_draft_contract_requires_confirmation(self):
        contract = get_action_contract(
            "social_media",
            "gmail.send_draft",
        )

        self.assertIsNotNone(contract)
        self.assertEqual(contract.execution_mode, "tool")
        self.assertEqual(contract.tool_name, "gmail.send_draft")
        self.assertTrue(contract.requires_confirmation)

    def test_adapter_passes_only_draft_id_and_digest(self):
        step = SimpleNamespace(
            input_data={
                "draft_id": "draft-123",
                "payload_sha256": "a" * 64,
                "body": "PRIVATE EMAIL CONTENT",
                "recipient": "private@example.com",
            }
        )

        result = self.adapter._build_tool_input(
            step,
            "gmail.send_draft",
        )

        self.assertEqual(
            result,
            {
                "draft_id": "draft-123",
                "payload_sha256": "a" * 64,
            },
        )

    def test_confirmation_metadata_survives_but_token_is_removed(self):
        step = SimpleNamespace(agent_type="social_media")
        contract = SimpleNamespace(
            execution_mode="tool",
            tool_name="gmail.send_draft",
        )

        result = {
            "status": "requires_confirmation",
            "tool": "gmail.send_draft",
            "confirmation_id": "confirmation-123",
            "confirmation_token": "SECRET-TOKEN",
            "expires_at": "2026-12-08T10:00:00Z",
            "message": "Approval required",
            "output": {
                "body": "PRIVATE EMAIL CONTENT",
            },
        }

        safe = AgentCore._sanitize_gmail_tool_result(
            step,
            result,
            contract,
        )

        self.assertEqual(
            safe["confirmation_id"],
            "confirmation-123",
        )
        self.assertEqual(
            safe["expires_at"],
            "2026-12-08T10:00:00Z",
        )
        self.assertNotIn("confirmation_token", safe)
        self.assertNotIn("PRIVATE EMAIL CONTENT", str(safe))

    def test_send_result_excludes_private_email_content(self):
        step = SimpleNamespace(agent_type="social_media")
        contract = SimpleNamespace(
            execution_mode="tool",
            tool_name="gmail.send_draft",
        )

        result = {
            "status": "success",
            "tool": "gmail.send_draft",
            "execution_time_ms": 120,
            "output": {
                "status": "sent",
                "draft_id": "draft-123",
                "sent_at": "2026-12-08T09:00:00Z",
                "body": "PRIVATE EMAIL CONTENT",
                "recipient": "private@example.com",
            },
        }

        safe = AgentCore._sanitize_gmail_tool_result(
            step,
            result,
            contract,
        )

        self.assertEqual(safe["status"], "success")
        self.assertEqual(
            safe["output"]["status"],
            "sent",
        )
        self.assertEqual(
            safe["output"]["draft_id"],
            "draft-123",
        )
        self.assertNotIn("body", safe["output"])
        self.assertNotIn("recipient", safe["output"])
        self.assertNotIn("PRIVATE EMAIL CONTENT", str(safe))
