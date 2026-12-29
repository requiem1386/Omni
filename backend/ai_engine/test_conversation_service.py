from django.contrib.auth import get_user_model
from django.test import TestCase

from ai_engine.models import Conversation, Message
from ai_engine.services.conversation_service import ConversationService


class ConversationServiceTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            username="testuser",
            email="testuser@example.com",
            password="TestPassword123!",
        )

        self.other_user = User.objects.create_user(
            username="otheruser",
            email="otheruser@example.com",
            password="TestPassword123!",
        )

        self.conversation = ConversationService.create_conversation(
            user=self.user,
        )

    def test_create_conversation(self):
        self.assertEqual(self.conversation.user, self.user)
        self.assertEqual(
            self.conversation.title,
            "New Conversation",
        )
        self.assertTrue(self.conversation.is_active)

    def test_get_conversation(self):
        result = ConversationService.get_conversation(
            self.user,
            self.conversation.id,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result.id, self.conversation.id)

    def test_user_cannot_access_other_users_conversation(self):
        result = ConversationService.get_conversation(
            self.other_user,
            self.conversation.id,
        )

        self.assertIsNone(result)

    def test_add_user_message(self):
        message = ConversationService.add_message(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="Hello OMNI AI",
        )

        self.assertEqual(message.role, Message.Role.USER)
        self.assertEqual(message.content, "Hello OMNI AI")

    def test_first_user_message_updates_title(self):
        ConversationService.add_message(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="Build a Django AI Agent",
        )

        self.conversation.refresh_from_db()

        self.assertEqual(
            self.conversation.title,
            "Build a Django AI Agent",
        )

    def test_add_assistant_message(self):
        message = ConversationService.add_message(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="Hello! How can I help?",
            provider="ollama",
            model_name="qwen2.5:1.5b",
        )

        self.assertEqual(message.role, Message.Role.ASSISTANT)
        self.assertEqual(message.provider, "ollama")

    def test_invalid_role_is_rejected(self):
        with self.assertRaises(ValueError):
            ConversationService.add_message(
                conversation=self.conversation,
                role="invalid",
                content="Test",
            )

    def test_get_history(self):
        ConversationService.add_message(
            self.conversation,
            Message.Role.USER,
            "Hello",
        )

        ConversationService.add_message(
            self.conversation,
            Message.Role.ASSISTANT,
            "Hi!",
        )

        result = ConversationService.get_history(
            self.user,
            self.conversation.id,
        )

        self.assertIsNotNone(result)
        self.assertEqual(len(result["messages"]), 2)

    def test_history_is_limited(self):
        for index in range(5):
            ConversationService.add_message(
                self.conversation,
                Message.Role.USER,
                f"Message {index}",
            )

        result = ConversationService.get_history(
            self.user,
            self.conversation.id,
            limit=2,
        )

        self.assertEqual(len(result["messages"]), 2)

    def test_other_user_cannot_get_history(self):
        result = ConversationService.get_history(
            self.other_user,
            self.conversation.id,
        )

        self.assertIsNone(result)

    def test_list_conversations(self):
        conversations = ConversationService.list_conversations(
            self.user
        )

        self.assertEqual(conversations.count(), 1)

    def test_archive_conversation(self):
        result = ConversationService.archive_conversation(
            self.user,
            self.conversation.id,
        )

        self.conversation.refresh_from_db()

        self.assertTrue(result)
        self.assertFalse(self.conversation.is_active)

    def test_delete_conversation(self):
        conversation_id = self.conversation.id

        result = ConversationService.delete_conversation(
            self.user,
            conversation_id,
        )

        self.assertTrue(result)
        self.assertFalse(
            Conversation.objects.filter(id=conversation_id).exists()
        )

    def test_delete_other_users_conversation_fails(self):
        result = ConversationService.delete_conversation(
            self.other_user,
            self.conversation.id,
        )

        self.assertFalse(result)
        self.assertTrue(
            Conversation.objects.filter(
                id=self.conversation.id
            ).exists()
        )
