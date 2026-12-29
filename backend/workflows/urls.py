
from django.urls import path

from workflows.views import (
    WorkflowListCreateView,
    WorkflowDetailView,
    WorkflowStatusView,
    WorkflowStepListCreateView,
    WorkflowStepDetailView,
    WorkflowRunListCreateView,
    WorkflowRunDetailView,
    WorkflowRunLogsView,
    WorkflowRunCancelView,
    WorkflowConfirmationDecisionView,
    WorkflowScheduleListCreateView,
WorkflowScheduleDetailView,
WorkflowScheduleStatusView,
WorkflowScheduleExecutionListView,
)


urlpatterns = [
    # Workflow management
    path(
        "",
        WorkflowListCreateView.as_view(),
        name="workflow-list-create",
    ),
    path(
        "<uuid:workflow_id>/",
        WorkflowDetailView.as_view(),
        name="workflow-detail",
    ),
    path(
        "<uuid:workflow_id>/status/",
        WorkflowStatusView.as_view(),
        name="workflow-status",
    ),

    # Workflow steps
    path(
        "<uuid:workflow_id>/steps/",
        WorkflowStepListCreateView.as_view(),
        name="workflow-step-list-create",
    ),
    path(
        "<uuid:workflow_id>/steps/<uuid:step_id>/",
        WorkflowStepDetailView.as_view(),
        name="workflow-step-detail",
    ),

    # Workflow runs
    path(
        "<uuid:workflow_id>/runs/",
        WorkflowRunListCreateView.as_view(),
        name="workflow-run-list-create",
    ),
    path(
        "runs/<uuid:run_id>/",
        WorkflowRunDetailView.as_view(),
        name="workflow-run-detail",
    ),
    path(
        "runs/<uuid:run_id>/logs/",
        WorkflowRunLogsView.as_view(),
        name="workflow-run-logs",
    ),
    path(
        "runs/<uuid:run_id>/cancel/",
        WorkflowRunCancelView.as_view(),
        name="workflow-run-cancel",
    ),

    # Toolkit confirmations
    path(
        "runs/<uuid:run_id>/confirmations/<uuid:confirmation_id>/decision/",
        WorkflowConfirmationDecisionView.as_view(),
        name="workflow-confirmation-decision",
    ),

path(
    "<uuid:workflow_id>/schedules/",
    WorkflowScheduleListCreateView.as_view(),
    name="workflow-schedule-list-create",
),

path(
    "<uuid:workflow_id>/schedules/<uuid:schedule_id>/",
    WorkflowScheduleDetailView.as_view(),
    name="workflow-schedule-detail",
),

path(
    "<uuid:workflow_id>/schedules/<uuid:schedule_id>/status/",
    WorkflowScheduleStatusView.as_view(),
    name="workflow-schedule-status",
),

path(
    "<uuid:workflow_id>/schedules/<uuid:schedule_id>/executions/",
    WorkflowScheduleExecutionListView.as_view(),
    name="workflow-schedule-executions",
),

]
