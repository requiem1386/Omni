from django.shortcuts import get_object_or_404

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.models import Project
from projects.serializers import (
    WorkspaceSerializer,
    ProjectSerializer,
    ProjectCreateSerializer,
    ProjectUpdateSerializer,
    FilePathSerializer,
    FileWriteSerializer,
)
from projects.services.workspace_service import WorkspaceService
from projects.services.filesystem_service import WorkspaceFileSystem


class WorkspaceAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        workspace = WorkspaceService.get_or_create_workspace(request.user)
        workspace.project_count = Project.objects.filter(
            workspace=workspace
        ).count()
        return Response(WorkspaceSerializer(workspace).data)


class ProjectListCreateAPIView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return WorkspaceService.list_projects(self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = ProjectCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = WorkspaceService.create_project(
            user=request.user,
            name=serializer.validated_data["name"],
            description=serializer.validated_data.get("description", ""),
        )

        return Response(
            ProjectSerializer(project).data,
            status=status.HTTP_201_CREATED,
        )


class ProjectDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_project(self, request, project_id):
        return get_object_or_404(
            Project.objects.select_related("workspace"),
            id=project_id,
            workspace__user=request.user,
        )

    def get(self, request, project_id):
        project = self.get_project(request, project_id)
        return Response(ProjectSerializer(project).data)

    def patch(self, request, project_id):
        project = self.get_project(request, project_id)
        serializer = ProjectUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        for field, value in serializer.validated_data.items():
            setattr(project, field, value)

        project.save()
        return Response(ProjectSerializer(project).data)

    def delete(self, request, project_id):
        project = self.get_project(request, project_id)
        project.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectFileBaseAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_project(self, request, project_id):
        return get_object_or_404(
            Project.objects.select_related("workspace"),
            id=project_id,
            workspace__user=request.user,
        )


class ProjectFileListAPIView(ProjectFileBaseAPIView):
    def get(self, request, project_id):
        project = self.get_project(request, project_id)
        path = request.query_params.get("path", "")

        try:
            result = WorkspaceFileSystem.list_directory(project, path)
        except (ValueError, OSError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result)


class ProjectFileReadAPIView(ProjectFileBaseAPIView):
    def post(self, request, project_id):
        serializer = FilePathSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = self.get_project(request, project_id)

        try:
            result = WorkspaceFileSystem.read_file(
                project,
                serializer.validated_data["path"],
            )
        except (ValueError, OSError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result)


class ProjectFileCreateAPIView(ProjectFileBaseAPIView):
    def post(self, request, project_id):
        serializer = FileWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = self.get_project(request, project_id)

        try:
            result = WorkspaceFileSystem.create_file(
                project,
                serializer.validated_data["path"],
                serializer.validated_data["content"],
            )
        except (ValueError, OSError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result, status=status.HTTP_201_CREATED)


class ProjectFileWriteAPIView(ProjectFileBaseAPIView):
    def put(self, request, project_id):
        serializer = FileWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = self.get_project(request, project_id)

        try:
            result = WorkspaceFileSystem.write_file(
                project,
                serializer.validated_data["path"],
                serializer.validated_data["content"],
            )
        except (ValueError, OSError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result, status=status.HTTP_200_OK)


class ProjectDirectoryCreateAPIView(ProjectFileBaseAPIView):
    def post(self, request, project_id):
        serializer = FilePathSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        project = self.get_project(request, project_id)

        try:
            result = WorkspaceFileSystem.create_directory(
                project,
                serializer.validated_data["path"],
            )
        except (ValueError, OSError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(result, status=status.HTTP_201_CREATED)
