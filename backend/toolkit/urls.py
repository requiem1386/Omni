
from django.urls import path

from toolkit.creative_media_views import (
    CreativeMediaListAPIView,
    CreativeMediaFileAPIView,
    CreativeMediaDetailAPIView,
    CreativeMediaEditAPIView,
    CreativeDocumentFileAPIView,
)

from toolkit.views import (
    ToolListAPIView,
    MyToolPermissionsAPIView,
    ToolExecutionAPIView,
    ToolConfirmationListAPIView,
    ToolConfirmationDecisionAPIView,
    ToolExecutionHistoryAPIView,
    ToolPermissionSettingsAPIView,
)


urlpatterns = [
    path(
        "creative-documents/<uuid:asset_id>/file/",
        CreativeDocumentFileAPIView.as_view(),
        name="creative-document-file",
    ),
    path("creative-media/edit/", CreativeMediaEditAPIView.as_view(), name="creative-media-edit"),
    path(
        "creative-media/",
        CreativeMediaListAPIView.as_view(),
        name="creative-media-list",
    ),
    path(
        "creative-media/<uuid:asset_id>/file/",
        CreativeMediaFileAPIView.as_view(),
        name="creative-media-file",
    ),
    path(
        "creative-media/<uuid:asset_id>/",
        CreativeMediaDetailAPIView.as_view(),
        name="creative-media-detail",
    ),

    path(
        "",
        ToolListAPIView.as_view(),
        name="tool-list",
    ),

    path(
        "permissions/",
        MyToolPermissionsAPIView.as_view(),
        name="tool-permissions",
    ),
    path(
    "permissions/settings/",
    ToolPermissionSettingsAPIView.as_view(),
    name="tool-permission-settings",
),

path(
    "permissions/settings/<uuid:tool_id>/",
    ToolPermissionSettingsAPIView.as_view(),
    name="tool-permission-settings-update",
),

    path(
        "execute/",
        ToolExecutionAPIView.as_view(),
        name="tool-execute",
    ),

    path(
        "confirmations/",
        ToolConfirmationListAPIView.as_view(),
        name="tool-confirmations",
    ),

    path(
        "confirmations/<uuid:confirmation_id>/decision/",
        ToolConfirmationDecisionAPIView.as_view(),
        name="tool-confirmation-decision",
    ),

    path(
        "executions/",
        ToolExecutionHistoryAPIView.as_view(),
        name="tool-execution-history",
    ),
]


