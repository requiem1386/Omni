
from django.urls import path

from .views import (
    TaskListCreateView,
    TaskDetailView,
    TaskStatusUpdateView,
    TaskConfirmationDecisionView,
    AgentTaskResultView,
)


urlpatterns = [
    path(
        "",
        TaskListCreateView.as_view(),
        name="task-list-create",
    ),

    path(
        "<uuid:id>/",
        TaskDetailView.as_view(),
        name="task-detail",
    ),

    path(
        "<uuid:id>/status/",
        TaskStatusUpdateView.as_view(),
        name="task-status-update",
    ),

    path(
        "<uuid:id>/confirmations/<uuid:confirmation_id>/decision/",
        TaskConfirmationDecisionView.as_view(),
        name="task-confirmation-decision",
    ),

    path(
        "<uuid:id>/result/",
        AgentTaskResultView.as_view(),
        name="task-agent-result",
    ),
]
