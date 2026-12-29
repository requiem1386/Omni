import re
import uuid

from django.db import transaction

from gmail_integration.models import GmailConnection
from gmail_integration.services.message_service import GmailMessageService
from gmail_integration.services.reply_draft_service import GmailReplyDraftService
from gmail_integration.services.send_service import GmailSendService
from toolkit.models import Tool
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import ToolDefinition, ToolNotFound


GMAIL_LIST_TOOL_NAME = "gmail.list_messages"
GMAIL_PROCESS_TOOL_NAME = "gmail.process_message"
GMAIL_REPLY_DRAFT_TOOL_NAME = "gmail.create_reply_draft"
GMAIL_SEND_TOOL_NAME = "gmail.send_draft"


def _gmail_list_messages_handler(*, user, input_data):
    if not getattr(user, "is_authenticated", False):
        raise ValueError("Authentication is required.")

    try:
        connection_id = uuid.UUID(str(input_data.get("connection_id")))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid Gmail connection ID is required.") from None

    max_results = input_data.get("max_results", 25)

    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= 100
    ):
        raise ValueError("max_results must be between 1 and 100.")

    connection = GmailConnection.objects.filter(
        id=connection_id,
        user=user,
        status=GmailConnection.Status.CONNECTED,
    ).first()

    if connection is None:
        raise ValueError("Connected Gmail account was not found.")

    try:
        result = GmailMessageService.list_messages(
            connection=connection,
            max_results=max_results,
        )
    except Exception:
        raise RuntimeError("Gmail operation failed.") from None

    messages = result.get("messages", [])

    return {
        "messages": [
            {
                "id": item["id"],
                "thread_id": item["thread_id"],
            }
            for item in messages
        ],
        "count": len(messages),
        "result_size_estimate": result["result_size_estimate"],
    }


def _gmail_process_message_handler(*, user, input_data):
    if not getattr(user, "is_authenticated", False):
        raise ValueError("Authentication is required.")

    try:
        connection_id = uuid.UUID(str(input_data.get("connection_id")))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid Gmail connection ID is required.") from None

    message_id = input_data.get("message_id")

    if (
        not isinstance(message_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", message_id)
    ):
        raise ValueError("A valid Gmail message ID is required.")

    from ai_engine.agents.handlers.social_media_gmail import (
        SocialMediaGmailHandler,
    )

    try:
        return SocialMediaGmailHandler.process_message(
            user=user,
            connection_id=connection_id,
            message_id=message_id,
        )
    except Exception:
        raise RuntimeError(
            "Gmail message processing failed."
        ) from None


def _gmail_create_reply_draft_handler(*, user, input_data):
    if not getattr(user, "is_authenticated", False):
        raise ValueError("Authentication is required.")

    if not isinstance(input_data, dict):
        raise ValueError("Invalid reply draft request.")

    if set(input_data.keys()) != {"connection_id", "message_id"}:
        raise ValueError("Invalid reply draft request fields.")

    try:
        connection_id = uuid.UUID(str(input_data["connection_id"]))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid Gmail connection ID is required.") from None

    message_id = input_data["message_id"]
    if (
        not isinstance(message_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", message_id)
    ):
        raise ValueError("A valid Gmail message ID is required.")

    try:
        draft = GmailReplyDraftService().create_reply_draft(
            user=user,
            connection_id=connection_id,
            message_id=message_id,
        )
    except Exception:
        raise RuntimeError(
            "Gmail reply draft generation failed."
        ) from None

    draft_id = draft.get("id") if isinstance(draft, dict) else None
    if not draft_id:
        raise RuntimeError("Gmail reply draft generation failed.")

    return {
        "status": "draft_created",
        "draft_id": str(draft_id),
        "sent": False,
    }


def _gmail_send_draft_handler(*, user, input_data):
    if not getattr(user, "is_authenticated", False):
        raise ValueError("Authentication is required.")

    if not isinstance(input_data, dict):
        raise ValueError("Invalid send request.")

    if set(input_data.keys()) != {"draft_id", "payload_sha256"}:
        raise ValueError("Invalid send request fields.")

    try:
        draft_id = uuid.UUID(str(input_data["draft_id"]))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A valid draft ID is required.") from None

    payload_sha256 = input_data["payload_sha256"]

    if (
        not isinstance(payload_sha256, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", payload_sha256)
    ):
        raise ValueError("Invalid draft digest.")

    try:
        return GmailSendService.send_draft(
            user=user,
            draft_id=draft_id,
            payload_sha256=payload_sha256,
        )
    except Exception:
        raise RuntimeError(
            "Gmail send operation failed. Check the draft status before taking further action."
        ) from None


def register_gmail_tools():
    definitions = (
        ToolDefinition(
            name=GMAIL_LIST_TOOL_NAME,
            display_name="Gmail List Messages",
            description=(
                "List opaque message and thread identifiers from "
                "the authenticated user's connected Gmail account."
            ),
            category="gmail",
            risk_level=Tool.RiskLevel.MEDIUM,
            requires_confirmation=False,
            handler=_gmail_list_messages_handler,
        ),
        ToolDefinition(
            name=GMAIL_PROCESS_TOOL_NAME,
            display_name="Gmail Analyze Message",
            description=(
                "Analyze one message from the authenticated user's "
                "connected Gmail account. Email content and analysis "
                "remain in private Gmail storage."
            ),
            category="gmail",
            risk_level=Tool.RiskLevel.MEDIUM,
            requires_confirmation=False,
            handler=_gmail_process_message_handler,
        ),
        ToolDefinition(
            name=GMAIL_REPLY_DRAFT_TOOL_NAME,
            display_name="Gmail Create Reply Draft",
            description=(
                "Generate a suggested reply using the local AI model and "
                "save it as an encrypted Gmail draft. Never sends email."
            ),
            category="gmail",
            risk_level=Tool.RiskLevel.MEDIUM,
            requires_confirmation=False,
            handler=_gmail_create_reply_draft_handler,
        ),
        ToolDefinition(
            name=GMAIL_SEND_TOOL_NAME,
            display_name="Gmail Send Approved Draft",
            description=(
                "Send an owned Gmail draft only after explicit user "
                "confirmation. Accepts only a draft ID and content digest."
            ),
            category="gmail",
            risk_level=Tool.RiskLevel.HIGH,
            requires_confirmation=True,
            handler=_gmail_send_draft_handler,
        ),
    )

    registered = []

    with transaction.atomic():
        for definition in definitions:
            Tool.objects.update_or_create(
                name=definition.name,
                defaults={
                    "display_name": definition.display_name,
                    "description": definition.description,
                    "category": definition.category,
                    "risk_level": definition.risk_level,
                    "requires_confirmation": (
                        definition.requires_confirmation
                    ),
                },
            )

            try:
                tool_registry.replace_handler(definition)
            except ToolNotFound:
                tool_registry.register_existing(definition)

            registered.append(definition.name)

    return registered
