
from django.db import transaction
from django.core.exceptions import PermissionDenied

from ai_engine.models import Conversation, Message


class ConversationService:

    DEFAULT_HISTORY_LIMIT = 20

    @staticmethod
    @transaction.atomic
    def create_conversation(user, title="New Conversation"):
        return Conversation.objects.create(
            user=user,
            title=title[:200],
        )

    @staticmethod
    def get_conversation(user, conversation_id):
        try:
            return Conversation.objects.get(
                id=conversation_id,
                user=user,
            )
        except Conversation.DoesNotExist:
            return None

    @staticmethod
    @transaction.atomic
    def add_message(
        conversation,
        role,
        content,
        provider="",
        model_name="",
        input_tokens=None,
        output_tokens=None,
        latency_ms=None,
        extra_data=None,
    ):
        if role not in Message.Role.values:
            raise ValueError("Invalid message role.")

        message = Message.objects.create(
            conversation=conversation,
            role=role,
            content=content,
            provider=provider,
            model_name=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            extra_data=extra_data or {},
        )

        if role == Message.Role.USER:
            if conversation.title == "New Conversation":
                conversation.title = content.strip()[:60] or "New Conversation"

        conversation.save(update_fields=["title", "updated_at"])

        return message

    @staticmethod
    def get_history(
        user,
        conversation_id,
        limit=None,
    ):
        conversation = ConversationService.get_conversation(
            user,
            conversation_id,
        )

        if conversation is None:
            return None

        limit = limit or ConversationService.DEFAULT_HISTORY_LIMIT

        messages = list(
            conversation.messages.order_by("-created_at")[:limit]
        )

        messages.reverse()

        return {
            "conversation": conversation,
            "messages": messages,
        }

    @staticmethod
    def list_conversations(user):
        return Conversation.objects.filter(
            user=user,
            is_active=True,
        ).order_by("-updated_at")

    @staticmethod
    def archive_conversation(user, conversation_id):
        conversation = ConversationService.get_conversation(
            user,
            conversation_id,
        )

        if conversation is None:
            return False

        conversation.is_active = False
        conversation.save(update_fields=["is_active", "updated_at"])

        return True

    @staticmethod
    def delete_conversation(user, conversation_id):
        conversation = ConversationService.get_conversation(
            user,
            conversation_id,
        )

        if conversation is None:
            return False

        conversation.delete()
        return True
