from rest_framework import serializers

from projects.models import Project, Workspace


class WorkspaceSerializer(serializers.ModelSerializer):
    project_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Workspace
        fields = ["id", "created_at", "updated_at", "project_count"]
        read_only_fields = fields


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "slug",
            "created_at",
            "updated_at",
        ]


class ProjectCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, trim_whitespace=True)
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    def validate_name(self, value):
        if not value:
            raise serializers.ValidationError("Project name is required.")
        return value


class ProjectUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=120,
        trim_whitespace=True,
        required=False,
    )
    description = serializers.CharField(
        max_length=5000,
        allow_blank=True,
        required=False,
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "At least one field must be provided."
            )
        if "name" in attrs and not attrs["name"]:
            raise serializers.ValidationError(
                {"name": "Project name cannot be empty."}
            )
        return attrs


class FilePathSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=500, trim_whitespace=True)


class FileReadSerializer(FilePathSerializer):
    pass


class FileWriteSerializer(FilePathSerializer):
    content = serializers.CharField(
        allow_blank=True,
        max_length=1_048_576,
    )


class DirectoryCreateSerializer(FilePathSerializer):
    pass
