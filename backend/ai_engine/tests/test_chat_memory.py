
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from ai_engine.models import Conversation, Message
from ai_engine.services.chat_service import (
    ChatService,
    ChatServiceError,
)
from memory.models import Memory, MemoryPreference


class ChatMemoryIntegrationTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            username="memory_user",
            email="memory@example.com",
            password="TestPassword123!",
        )

        self.other_user = User.objects.create_user(
            username="other_memory_user",
            email="other@example.com",
            password="TestPassword123!",
        )

        self.conversation = Conversation.objects.create(
            user=self.user,
            title="New Conversation",
        )

        self.router = Mock()

        self.provider = Mock()
        self.provider.model = "test-model"

        self.router.get_provider.return_value = self.provider
        self.router.generate.return_value = "Hello from OMNI AI"

        self.service = ChatService(router=self.router)

    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories"
    )
    def test_retrieves_memories_for_current_user(self, retrieve):
        retrieve.return_value = []

        self.service.send_message(
            self.user,
            self.conversation.id,
            "Hello",
        )

        retrieve.assert_called_once_with(
            user=self.user,
            query="Hello",
            limit=ChatService.MEMORY_LIMIT,
        )

    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories"
    )
    def test_memory_context_is_added_to_system_prompt(self, retrieve):
        memory = Mock()
        memory.title = "Programming Skill"
        memory.content = "User knows Python."

        retrieve.return_value = [memory]

        self.service.send_message(
            self.user,
            self.conversation.id,
            "Suggest a project",
        )

        system_prompt = self.router.generate.call_args.kwargs[
            "system_prompt"
        ]

        self.assertIn("User knows Python", system_prompt)
        self.assertIn("Relevant user memories", system_prompt)

    @patch(
        "ai_engine.services.chat_service.MemoryService.save_memory"
    )
    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_explicit_memory_is_saved(
        self,
        retrieve,
        save_memory,
    ):
        self.service.send_message(
            self.user,
            self.conversation.id,
            "یادت باشه من پایتون بلدم",
        )

        save_memory.assert_called_once()

        kwargs = save_memory.call_args.kwargs

        self.assertEqual(kwargs["user"], self.user)
        self.assertEqual(kwargs["content"], "من پایتون بلدم")
        self.assertEqual(kwargs["source"], "conversation")

    @patch(
        "ai_engine.services.chat_service.MemoryService.save_memory"
    )
    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_auto_capture_disabled_by_default(
        self,
        retrieve,
        save_memory,
    ):
        self.service.send_message(
            self.user,
            self.conversation.id,
            "من برنامه نویس پایتون هستم",
        )

        save_memory.assert_not_called()

    @patch(
        "ai_engine.services.chat_service.MemoryService.save_memory"
    )
    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_auto_capture_when_enabled(
        self,
        retrieve,
        save_memory,
    ):
        MemoryPreference.objects.create(
            user=self.user,
            auto_capture_enabled=True,
        )

        self.service.send_message(
            self.user,
            self.conversation.id,
            "من برنامه نویس پایتون هستم",
        )

        save_memory.assert_called_once()

    @patch(
        "ai_engine.services.chat_service.MemoryService.save_memory"
    )
    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_sensitive_information_is_not_captured(
        self,
        retrieve,
        save_memory,
    ):
        MemoryPreference.objects.create(
            user=self.user,
            auto_capture_enabled=True,
        )

        self.service.send_message(
            self.user,
            self.conversation.id,
            "یادت باشه password من 123456 است",
        )

        save_memory.assert_not_called()

    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        side_effect=RuntimeError("Memory unavailable"),
    )
    def test_chat_continues_if_memory_fails(self, retrieve):
        result = self.service.send_message(
            self.user,
            self.conversation.id,
            "Hello",
        )

        self.assertEqual(
            result["assistant_message"].content,
            "Hello from OMNI AI",
        )

    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_other_users_memory_is_never_requested(self, retrieve):
        Memory.objects.create(
            user=self.other_user,
            title="Private Memory",
            content="Private information",
        )

        self.service.send_message(
            self.user,
            self.conversation.id,
            "Hello",
        )

        retrieve.assert_called_once()

        self.assertEqual(
            retrieve.call_args.kwargs["user"],
            self.user,
        )

    @patch(
        "ai_engine.services.chat_service.MemoryService.retrieve_memories",
        return_value=[],
    )
    def test_assistant_response_is_saved(self, retrieve):
        self.service.send_message(
            self.user,
            self.conversation.id,
            "Hello",
        )

        self.assertTrue(
            Message.objects.filter(
                conversation=self.conversation,
                role=Message.Role.ASSISTANT,
                content="Hello from OMNI AI",
            ).exists()
        )
