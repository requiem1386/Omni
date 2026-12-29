from django.urls import path

from gmail_integration.views import (
    GmailOAuthStartView,
    GmailOAuthCallbackView,
    GmailConnectionListView,
    GmailConnectionDisconnectView,
    GmailMessageListView,
    GmailMessageDetailView,
    GmailMessageAnalysisView,
    GmailMessageAutoReplyView,
    GmailReplyDraftCreateView,
    GmailDraftListCreateView,
    GmailDraftDetailView,
    GmailDraftSendRequestView,
    GmailDraftSendExecuteView,
)


urlpatterns = [
    path(
        "oauth/start/",
        GmailOAuthStartView.as_view(),
        name="gmail-oauth-start",
    ),
    path(
        "oauth/callback/",
        GmailOAuthCallbackView.as_view(),
        name="gmail-oauth-callback",
    ),
    path(
        "connections/",
        GmailConnectionListView.as_view(),
        name="gmail-connection-list",
    ),
    path(
        "connections/<str:connection_id>/disconnect/",
        GmailConnectionDisconnectView.as_view(),
        name="gmail-connection-disconnect",
    ),
    path(
        "drafts/",
        GmailDraftListCreateView.as_view(),
        name="gmail-draft-list-create",
    ),
    path(
        "drafts/<str:draft_id>/",
        GmailDraftDetailView.as_view(),
        name="gmail-draft-detail",
    ),
    path(
        "messages/",
        GmailMessageListView.as_view(),
        name="gmail-message-list",
    ),
    path(
        "messages/<str:message_id>/",
        GmailMessageDetailView.as_view(),
        name="gmail-message-detail",
    ),
    path(
        "messages/<str:message_id>/analysis/",
        GmailMessageAnalysisView.as_view(),
        name="gmail-message-analysis",
    ),
    path(
        "messages/<str:message_id>/reply-draft/",
        GmailReplyDraftCreateView.as_view(),
        name="gmail-reply-draft-create",
    ),
    path(
    "drafts/<str:draft_id>/send/request/",
    GmailDraftSendRequestView.as_view(),
    name="gmail-draft-send-request",
    ),
    path(
    "drafts/<str:draft_id>/send/execute/",
    GmailDraftSendExecuteView.as_view(),
    name="gmail-draft-send-execute",
    ),    path(
        "messages/<str:message_id>/auto-reply/",
        GmailMessageAutoReplyView.as_view(),
        name="gmail-message-auto-reply",
    ),
]

