from django.urls import path

from ai_engine.voice_views import VoiceChatAPIView

from ai_engine.views import (
    ConversationListCreateView,
    ConversationDetailView,
    ConversationArchiveView,
    ConversationDeleteView,
    ChatAPIView,
    CodePlanningAPIView,
    CodingExecutionAPIView,
)

urlpatterns = [
    path(
        "conversations/<uuid:pk>/voice/",
        VoiceChatAPIView.as_view(),
        name="voice-chat",
    ),
    path(
        "conversations/",
        ConversationListCreateView.as_view(),
        name="conversation-list-create",
    ),
    path(
        "conversations/<uuid:pk>/",
        ConversationDetailView.as_view(),
        name="conversation-detail",
    ),
    path(
        "conversations/<uuid:pk>/chat/",
        ChatAPIView.as_view(),
        name="conversation-chat",
    ),
    path(
        "conversations/<uuid:pk>/archive/",
        ConversationArchiveView.as_view(),
        name="conversation-archive",
    ),
    path(
        "conversations/<uuid:pk>/delete/",
        ConversationDeleteView.as_view(),
        name="conversation-delete",
    ),
    path(
        "coding/projects/<uuid:project_id>/plan/",
        CodePlanningAPIView.as_view(),
        name="coding-project-plan",
    ),
    path(
        "coding/projects/<uuid:project_id>/execute/",
        CodingExecutionAPIView.as_view(),
        name="coding-project-execute",
    ),
]
