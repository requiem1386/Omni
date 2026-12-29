from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from ai_engine.models import Conversation, Message
from ai_engine.services.chat_service import ChatServiceError


User = get_user_model()


class VoiceChatAPIViewTests(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="voice_user",
            email="voice_user@test.com",
            password="StrongTestPassword123!",
        )

        self.client.force_authenticate(user=self.user)

        self.conversation = Conversation.objects.create(
            user=self.user,
            title="Voice Conversation",
        )

        self.url = reverse(
            "voice-chat",
            kwargs={"pk": self.conversation.pk},
        )

    def make_audio(self, content=b"fake-audio"):
        return SimpleUploadedFile(
            "command.webm",
            content,
            content_type="audio/webm",
        )

    def test_missing_audio_is_rejected(self):
        response = self.client.post(self.url, {}, format="multipart")

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_empty_audio_is_rejected(self):
        response = self.client.post(
            self.url,
            {"audio": self.make_audio(b"")},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch("ai_engine.voice_views.transcribe_audio")
    def test_no_speech_returns_422(self, mock_transcribe):
        mock_transcribe.return_value = {
            "text": "",
            "language": "fa",
            "language_probability": 0.95,
        }

        response = self.client.post(
            self.url,
            {"audio": self.make_audio()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

        mock_transcribe.assert_called_once()

    @patch("ai_engine.voice_views.ChatService.send_message")
    @patch("ai_engine.voice_views.transcribe_audio")
    def test_voice_command_reaches_chat_service(
        self,
        mock_transcribe,
        mock_send,
    ):
        mock_transcribe.return_value = {
            "text": "سلام، حالت چطوره؟",
            "language": "fa",
            "language_probability": 0.98,
        }

        assistant_message = Message.objects.create(
            conversation=self.conversation,
            role="assistant",
            content="سلام! خوبم، ممنون.",
            provider="ollama",
            model_name="qwen2.5:0.5b",
            latency_ms=100,
        )

        mock_send.return_value = {
            "user_message": "سلام، حالت چطوره؟",
            "assistant_message": assistant_message,
            "provider": "ollama",
            "model": "qwen2.5:0.5b",
            "latency_ms": 100,
            "memories_used": 0,
        }

        response = self.client.post(
            self.url,
            {"audio": self.make_audio()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["transcription"]["text"],
            "سلام، حالت چطوره؟",
        )

        self.assertEqual(
            response.data["assistant_message"]["content"],
            "سلام! خوبم، ممنون.",
        )

        mock_send.assert_called_once()
        self.assertIn(
            "Always respond in Persian",
            mock_send.call_args.kwargs["system_prompt_suffix"],
        )

    @patch("ai_engine.voice_views.transcribe_audio")
    def test_user_cannot_access_another_users_conversation(
        self,
        mock_transcribe,
    ):
        another_user = User.objects.create_user(
            username="another_voice_user",
            email="another_voice_user@test.com",
            password="AnotherStrongPassword123!",
        )

        another_conversation = Conversation.objects.create(
            user=another_user,
            title="Private Voice Conversation",
        )

        url = reverse(
            "voice-chat",
            kwargs={"pk": another_conversation.pk},
        )

        response = self.client.post(
            url,
            {"audio": self.make_audio()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        mock_transcribe.assert_not_called()

    def test_unauthenticated_user_cannot_use_voice_endpoint(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.url,
            {"audio": self.make_audio()},
            format="multipart",
        )

        self.assertIn(
            response.status_code,
            [
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
            ],
        )

    @patch("ai_engine.voice_views.ChatService.send_message")
    @patch("ai_engine.voice_views.transcribe_audio")
    def test_chat_service_error_returns_502(
        self,
        mock_transcribe,
        mock_send,
    ):
        mock_transcribe.return_value = {
            "text": "Hello",
            "language": "en",
            "language_probability": 0.99,
        }

        mock_send.side_effect = ChatServiceError(
            "Provider unavailable"
        )

        response = self.client.post(
            self.url,
            {"audio": self.make_audio()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_502_BAD_GATEWAY,
        )
