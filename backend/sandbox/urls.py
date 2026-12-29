

from django.urls import path 
from sandbox.views import (
    SandboxJobListCreateAPIView,
    SandboxJobDetailAPIView,
    SandboxJobCancelAPIView,
    SandboxArtifactDownloadAPIView,
    TerminalSessionListCreateAPIView,
    TerminalSessionStopAPIView,
    TerminalSessionTicketAPIView,
)


urlpatterns = [
    path(
        "terminal/sessions/",
        TerminalSessionListCreateAPIView.as_view(),
        name="terminal-session-list-create",
    ),
    path(
        "terminal/sessions/<uuid:session_id>/stop/",
        TerminalSessionStopAPIView.as_view(),
        name="terminal-session-stop",
    ),
    path(
        "terminal/sessions/<uuid:session_id>/ticket/",
        TerminalSessionTicketAPIView.as_view(),
        name="terminal-session-ticket",
    ),
    path(
        "jobs/",
        SandboxJobListCreateAPIView.as_view(),
        name="sandbox-job-list-create",
    ),
    path(
        "jobs/<uuid:job_id>/",
        SandboxJobDetailAPIView.as_view(),
        name="sandbox-job-detail",
    ),
    path(
        "jobs/<uuid:job_id>/cancel/",
        SandboxJobCancelAPIView.as_view(),
        name="sandbox-job-cancel",
    ),
    path(
        "jobs/<uuid:job_id>/artifact/",
        SandboxArtifactDownloadAPIView.as_view(),
        name="sandbox-artifact-download",
    ),
    path(
        "jobs/<uuid:job_id>/artifact/<str:artifact_type>/",
        SandboxArtifactDownloadAPIView.as_view(),
        name="sandbox-artifact-download-by-type",
    ),
]

