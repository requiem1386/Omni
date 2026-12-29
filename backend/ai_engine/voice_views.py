import logging

from django.conf import settings

from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_engine.models import Message
from ai_engine.serializers import MessageSerializer
from ai_engine.services.chat_service import (
    ChatService,
    ChatServiceError,
)
from ai_engine.services.conversation_service import ConversationService
from ai_engine.services.llm_router import LLMRouter
from ai_engine.services.voice_service import transcribe_audio
from ai_engine.services.voice_orchestrator import (
    resolve_voice_command,
    execute_voice_command,
    execute_voice_tool_command,
    resolve_confirmation_phrase,
    execute_voice_confirmation,
)
logger = logging.getLogger(__name__)


VOICE_SYSTEM_PROMPT = """
You are responding through OmniAI Voice Assistant.
Always respond in Persian (Farsi), using natural and clear Iranian Persian.
Never answer in English, even if the transcribed user input contains English words.
Treat the user message as speech-to-text transcription, which may contain recognition errors.
Use context to understand the likely intent, but never invent missing information.
If the command is unclear, ask the user to repeat it in Persian.
Keep spoken responses concise and natural.
"""


class VoiceChatAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    MAX_AUDIO_SIZE = 15 * 1024 * 1024

    def post(self, request, pk):
        conversation = ConversationService.get_conversation(
            request.user,
            pk,
        )

        if conversation is None or not conversation.is_active:
            return Response(
                {"detail": "Conversation not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        audio = request.FILES.get("audio")

        if audio is None:
            return Response(
                {"detail": "Audio file is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if audio.size == 0:
            return Response(
                {"detail": "Audio file is empty."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if audio.size > self.MAX_AUDIO_SIZE:
            return Response(
                {"detail": "Audio file exceeds the 15 MB limit."},
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )

        try:
            transcription = transcribe_audio(audio)
        except Exception as exc:
            logger.exception(
                "Local voice transcription failed. ErrorType=%s",
                type(exc).__name__,
            )
            return Response(
                {"detail": "Local speech recognition failed."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        text = transcription["text"]

        if not text.strip():
            return Response(
                {
                    "detail": "No speech was detected.",
                    "transcription": transcription,
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        pending_confirmation_id = request.data.get("confirmation_id")

        if pending_confirmation_id:
            decision = resolve_confirmation_phrase(text)

            if decision is None:
                return Response(
                    {
                        "transcription": transcription,
                        "orchestration": {
                            "handled": True,
                            "kind": "confirmation_pending",
                            "requires_confirmation": True,
                            "confirmation_id": pending_confirmation_id,
                            "spoken_response": (
                                "متوجه نشدم. لطفاً واضح بگویید "
                                "تأیید می‌کنم یا لغو می‌کنم."
                            ),
                        },
                    },
                    status=status.HTTP_200_OK,
                )

            try:
                confirmation_result = execute_voice_confirmation(
                    user=request.user,
                    confirmation_id=pending_confirmation_id,
                    decision=decision,
                )

                if confirmation_result["status"] == "executed":
                    spoken_response = (
                        "تأیید شما ثبت شد و عملیات اجرا شد."
                    )
                else:
                    spoken_response = (
                        "درخواست لغو شد و عملیاتی اجرا نشد."
                    )

                return Response(
                    {
                        "transcription": transcription,
                        "orchestration": {
                            "handled": True,
                            "kind": "confirmation_result",
                            "confirmation_status": confirmation_result["status"],
                            "requires_confirmation": False,
                            "spoken_response": spoken_response,
                        },
                    },
                    status=status.HTTP_200_OK,
                )

            except Exception:
                logger.exception("Voice confirmation failed.")
                return Response(
                    {
                        "transcription": transcription,
                        "orchestration": {
                            "handled": True,
                            "kind": "confirmation_error",
                            "requires_confirmation": False,
                            "spoken_response": (
                                "تأیید انجام نشد. ممکن است درخواست منقضی "
                                "شده یا قبلاً پردازش شده باشد."
                            ),
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
        orchestration = resolve_voice_command(text)
        try:
            orchestration = execute_voice_command(
                request.user,
                orchestration,
            )
            orchestration = execute_voice_tool_command(
                request.user,
                orchestration,
            )
        except Exception:
            logger.exception("Voice command execution failed.")
            orchestration.update({
                "kind": "execution_error",
                "spoken_response": "اجرای این فرمان با خطا مواجه شد. لطفاً دوباره تلاش کنید.",
            })

        if (
            orchestration.get("kind") == "navigation"
            and orchestration.get("navigate_to")
        ):
            return Response(
                {
                    "transcription": transcription,
                    "orchestration": orchestration,
                },
                status=status.HTTP_200_OK,
            )

        try:
            voice_router = LLMRouter(
                ollama_model=getattr(
                    settings,
                    "VOICE_OLLAMA_MODEL",
                    getattr(settings, "OLLAMA_MODEL", "qwen2.5:1.5b"),
                )
            )
            result = ChatService(router=voice_router).send_message(
                user=request.user,
                conversation_id=conversation.id,
                content=text,
                provider_name="ollama",
                system_prompt_suffix=VOICE_SYSTEM_PROMPT,
            )
        except ValueError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ChatServiceError:
            return Response(
                {"detail": "AI service is temporarily unavailable."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "transcription": transcription,
                "orchestration": orchestration,
                "user_message": result["user_message"],
                "assistant_message": MessageSerializer(
                    result["assistant_message"]
                ).data,
                "provider": result["provider"],
                "model": result["model"],
                "latency_ms": result["latency_ms"],
                "memories_used": result["memories_used"],
            },
            status=status.HTTP_200_OK,
        )




