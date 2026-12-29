from django.urls import path

from projects.views import (
    WorkspaceAPIView,
    ProjectListCreateAPIView,
    ProjectDetailAPIView,
    ProjectFileListAPIView,
    ProjectFileReadAPIView,
    ProjectFileWriteAPIView,
    ProjectFileCreateAPIView,
    ProjectDirectoryCreateAPIView,
)

urlpatterns = [
    path("workspace/", WorkspaceAPIView.as_view(), name="workspace"),
    path("", ProjectListCreateAPIView.as_view(), name="project-list-create"),
    path("<uuid:project_id>/", ProjectDetailAPIView.as_view(), name="project-detail"),
    path(
        "<uuid:project_id>/files/",
        ProjectFileListAPIView.as_view(),
        name="project-file-list",
    ),
    path(
        "<uuid:project_id>/files/read/",
        ProjectFileReadAPIView.as_view(),
        name="project-file-read",
    ),
    path(
        "<uuid:project_id>/files/create/",
        ProjectFileCreateAPIView.as_view(),
        name="project-file-create",
    ),
    path(
        "<uuid:project_id>/files/write/",
        ProjectFileWriteAPIView.as_view(),
        name="project-file-write",
    ),
    path(
        "<uuid:project_id>/files/directory/",
        ProjectDirectoryCreateAPIView.as_view(),
        name="project-directory-create",
    ),
]
