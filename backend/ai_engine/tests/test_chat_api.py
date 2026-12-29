
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from ai_engine.models import Conversation, Message
from ai_engine.services.chat_service import ChatServiceError


User = get_user_model()


class ChatAPIViewTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="chat_user",
            email="chat_user@test.com",
            password="StrongTestPassword123!",
        )

        self.client.force_authenticate(user=self.user)

        self.conversation = Conversation.objects.create(
            user=self.user,
            title="Test Conversation",
        )

        self.url = reverse(
            "conversation-chat",
            kwargs={"pk": self.conversation.pk},
        )

    @patch("ai_engine.views.ChatService.send_message")
    def test_authenticated_user_can_send_message(self, mock_send):
        user_message = Message.objects.create(
            conversation=self.conversation,
            role="user",
            content="Hello",
        )

        assistant_message = Message.objects.create(
            conversation=self.conversation,
            role="assistant",
            content="Hello! How can I help?",
            provider="ollama",
            model_name="qwen2.5:0.5b",
            latency_ms=100,
        )

        mock_send.return_value = {
            "user_message": user_message,
            "assistant_message": assistant_message,
            "provider": "ollama",
            "model": "qwen2.5:0.5b",
            "latency_ms": 100,
            "memories_used": 0,
        }

        response = self.client.post(
            self.url,
            {
                "content": "Hello",
                "provider": "ollama",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["user_message"]["content"],
            "Hello",
        )

        self.assertEqual(
            response.data["assistant_message"]["content"],
            "Hello! How can I help?",
        )

        mock_send.assert_called_once()

    def test_unauthenticated_user_cannot_send_message(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.url,
            {"content": "Hello"},
            format="json",
        )

        self.assertIn(
            response.status_code,
            [
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            ],
        )

    @patch("ai_engine.views.ChatService.send_message")
    def test_user_cannot_access_another_users_conversation(
        self,
        mock_send,
    ):
        another_user = User.objects.create_user(
            username="another_user",
            email="another_user@test.com",
            password="AnotherStrongPassword123!",
        )

        another_conversation = Conversation.objects.create(
            user=another_user,
            title="Private Conversation",
        )

        url = reverse(
            "conversation-chat",
            kwargs={"pk": another_conversation.pk},
        )

        response = self.client.post(
            url,
            {"content": "Access another conversation"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        mock_send.assert_not_called()

    @patch("ai_engine.views.ChatService.send_message")
    def test_inactive_conversation_returns_404(self, mock_send):
        self.conversation.is_active = False
        self.conversation.save(update_fields=["is_active"])

        response = self.client.post(
            self.url,
            {"content": "Hello"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        mock_send.assert_not_called()

    def test_empty_message_is_rejected(self):
        response = self.client.post(
            self.url,
            {"content": ""},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_missing_message_is_rejected(self):
        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch("ai_engine.views.ChatService.send_message")
    def test_ai_service_error_returns_502(self, mock_send):
        mock_send.side_effect = ChatServiceError(
            "Provider unavailable"
        )

        response = self.client.post(
            self.url,
            {"content": "Hello"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_502_BAD_GATEWAY,
        )

        self.assertEqual(
            response.data["detail"],
            "AI service is temporarily unavailable.",
        )
