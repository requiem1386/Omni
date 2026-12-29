import hashlib
import json
import os
import shutil
import tempfile
import uuid
import zipfile

from pathlib import Path, PurePosixPath

from django.conf import settings

from projects.services.filesystem_service import WorkspaceFileSystem


class ProjectWorkspaceSyncError(RuntimeError):
    pass


class ProjectWorkspaceConflict(ProjectWorkspaceSyncError):
    def __init__(self, conflicts):
        self.conflicts = conflicts
        super().__init__("Project workspace contains conflicting changes.")


class ProjectWorkspaceSync:
    MAX_FILES = 2000
    MAX_FILE_BYTES = 25 * 1024 * 1024
    MAX_TOTAL_BYTES = 500 * 1024 * 1024

    IGNORED_DIRS = {
        ".git",
        ".next",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        ".idea",
        ".vscode",
    }

    IGNORED_FILES = {
        ".env",
        ".env.local",
        ".env.development",
        ".env.production",
        "id_rsa",
        "id_ed25519",
    }

    def __init__(self, snapshot_root=None):
        self.snapshot_root = Path(
            snapshot_root or (
                Path(settings.MEDIA_ROOT) / "project-snapshots"
            )
        ).resolve()

    @staticmethod
    def _digest(path):
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _safe_relative(value):
        if not isinstance(value, str) or not value:
            raise ProjectWorkspaceSyncError("Invalid relative path.")

        path = PurePosixPath(value)

        if path.is_absolute() or "\\" in value or "\x00" in value:
            raise ProjectWorkspaceSyncError("Unsafe relative path.")

        if any(part in {"", ".", ".."} for part in path.parts):
            raise ProjectWorkspaceSyncError("Unsafe path segment.")

        if ":" in value:
            raise ProjectWorkspaceSyncError("Drive-qualified paths are forbidden.")

        return path

    @classmethod
    def _is_ignored(cls, relative):
        parts = relative.parts
        name = parts[-1]

        if any(part.lower() in cls.IGNORED_DIRS for part in parts[:-1]):
            return True

        if name.lower() in cls.IGNORED_FILES:
            return True

        if name.lower().startswith(".env."):
            return True

        if name.lower().endswith((
            ".pem", ".key", ".p12", ".pfx",
        )):
            return True

        return False

    @classmethod
    def _inventory(cls, root):
        root = Path(root).resolve()

        if not root.is_dir():
            raise ProjectWorkspaceSyncError(
                "Project workspace does not exist."
            )

        manifest = {}
        total_size = 0

        for current, directories, filenames in os.walk(
            root,
            topdown=True,
            followlinks=False,
        ):
            current_path = Path(current)

            safe_directories = []
            for directory in directories:
                candidate = current_path / directory

                if directory.lower() in cls.IGNORED_DIRS:
                    continue

                if candidate.is_symlink():
                    raise ProjectWorkspaceSyncError(
                        "Symbolic links are not allowed in project workspaces."
                    )

                safe_directories.append(directory)

            directories[:] = safe_directories

            for filename in filenames:
                source = current_path / filename

                if source.is_symlink() or not source.is_file():
                    raise ProjectWorkspaceSyncError(
                        "Unsupported filesystem entry."
                    )

                relative = source.relative_to(root).as_posix()
                safe_relative = cls._safe_relative(relative)

                if cls._is_ignored(safe_relative):
                    continue

                size = source.stat().st_size

                if size > cls.MAX_FILE_BYTES:
                    raise ProjectWorkspaceSyncError(
                        f"File exceeds size limit: {relative}"
                    )

                total_size += size

                if total_size > cls.MAX_TOTAL_BYTES:
                    raise ProjectWorkspaceSyncError(
                        "Project exceeds total snapshot size limit."
                    )

                if len(manifest) >= cls.MAX_FILES:
                    raise ProjectWorkspaceSyncError(
                        "Project exceeds file count limit."
                    )

                manifest[relative] = {
                    "sha256": cls._digest(source),
                    "size": size,
                }

        return manifest

    def create_snapshot(self, project, snapshot_id=None):
        project_root = WorkspaceFileSystem.project_root(project)
        baseline = self._inventory(project_root)

        snapshot_id = snapshot_id or uuid.uuid4().hex
        if (
            not isinstance(snapshot_id, str)
            or not snapshot_id.isalnum()
            or len(snapshot_id) > 64
        ):
            raise ValueError("INVALID_PROJECT_SNAPSHOT_ID")
        self.snapshot_root.mkdir(parents=True, exist_ok=True)

        snapshot_dir = self.snapshot_root / snapshot_id
        source_dir = snapshot_dir / "source"

        snapshot_dir.mkdir(mode=0o700)
        source_dir.mkdir(mode=0o700)

        try:
            for relative in baseline:
                source = project_root / Path(*self._safe_relative(relative).parts)
                destination = source_dir / Path(*self._safe_relative(relative).parts)

                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)

            metadata = {
                "snapshot_id": snapshot_id,
                "project_id": str(project.pk),
                "manifest": baseline,
            }

            manifest_path = snapshot_dir / "manifest.json"
            manifest_path.write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            return {
                "snapshot_id": snapshot_id,
                "snapshot_path": str(source_dir),
                "manifest": baseline,
                "file_count": len(baseline),
            }

        except Exception:
            shutil.rmtree(snapshot_dir, ignore_errors=True)
            raise

    def apply_snapshot_changes(
        self,
        project,
        snapshot_id,
        modified_workspace,
        *,
        allow_deletions=False,
    ):
        if not isinstance(snapshot_id, str) or not snapshot_id.isalnum():
            raise ProjectWorkspaceSyncError("Invalid snapshot identifier.")

        snapshot_dir = (self.snapshot_root / snapshot_id).resolve()

        try:
            snapshot_dir.relative_to(self.snapshot_root)
        except ValueError as exc:
            raise ProjectWorkspaceSyncError("Invalid snapshot path.") from exc

        manifest_path = snapshot_dir / "manifest.json"

        if not manifest_path.is_file():
            raise ProjectWorkspaceSyncError("Snapshot manifest not found.")

        metadata = json.loads(manifest_path.read_text(encoding="utf-8"))

        if metadata.get("project_id") != str(project.pk):
            raise ProjectWorkspaceSyncError(
                "Snapshot belongs to another project."
            )

        baseline = metadata.get("manifest", {})
        project_root = WorkspaceFileSystem.project_root(project)
        modified_workspace = Path(modified_workspace).resolve()

        if not modified_workspace.is_dir():
            raise ProjectWorkspaceSyncError(
                "Modified workspace does not exist."
            )

        updated = self._inventory(modified_workspace)
        current = self._inventory(project_root)

        changed = {
            path for path, info in updated.items()
            if path not in baseline
            or info["sha256"] != baseline[path]["sha256"]
        }

        deleted = set(baseline) - set(updated)

        if deleted and not allow_deletions:
            raise ProjectWorkspaceSyncError(
                "Project file deletion requires explicit approval."
            )

        conflicts = []

        for relative in changed | deleted:
            original = baseline.get(relative)
            current_info = current.get(relative)

            if original is None:
                if current_info is not None:
                    conflicts.append(relative)
            elif current_info is None:
                conflicts.append(relative)
            elif current_info["sha256"] != original["sha256"]:
                conflicts.append(relative)

        if conflicts:
            raise ProjectWorkspaceConflict(sorted(conflicts))

        for relative in sorted(changed):
            safe = self._safe_relative(relative)
            source = modified_workspace.joinpath(*safe.parts)
            destination = project_root.joinpath(*safe.parts)

            if not source.is_file() or source.is_symlink():
                raise ProjectWorkspaceSyncError(
                    f"Invalid changed file: {relative}"
                )

            destination.parent.mkdir(parents=True, exist_ok=True)

            if destination.exists() and destination.is_symlink():
                raise ProjectWorkspaceSyncError(
                    f"Unsafe destination: {relative}"
                )

            temp_path = None

            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=str(destination.parent),
                    prefix=".omni-sync-",
                    delete=False,
                ) as temp:
                    temp_path = Path(temp.name)

                    with source.open("rb") as input_file:
                        shutil.copyfileobj(input_file, temp)

                    temp.flush()
                    os.fsync(temp.fileno())

                os.replace(temp_path, destination)
                temp_path = None

            finally:
                if temp_path is not None:
                    temp_path.unlink(missing_ok=True)

        for relative in sorted(deleted):
            safe = self._safe_relative(relative)
            target = project_root.joinpath(*safe.parts)

            if target.is_file() and not target.is_symlink():
                target.unlink()

        return {
            "status": "success",
            "updated_files": sorted(changed),
            "deleted_files": sorted(deleted),
            "updated_count": len(changed),
            "deleted_count": len(deleted),
        }

    def create_project_zip(self, project, output_path):
        project_root = WorkspaceFileSystem.project_root(project)
        manifest = self._inventory(project_root)

        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(
            output_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
        ) as archive:
            for relative in sorted(manifest):
                safe = self._safe_relative(relative)
                source = project_root.joinpath(*safe.parts)

                if source.is_symlink() or not source.is_file():
                    raise ProjectWorkspaceSyncError(
                        f"Unsafe project file: {relative}"
                    )

                if self._digest(source) != manifest[relative]["sha256"]:
                    raise ProjectWorkspaceSyncError(
                        f"Project changed while packaging: {relative}"
                    )

                archive.write(source, arcname=relative)

        return {
            "status": "success",
            "path": str(output_path),
            "file_count": len(manifest),
            "size": output_path.stat().st_size,
        }

    def delete_snapshot(self, snapshot_id):
        if not isinstance(snapshot_id, str) or not snapshot_id.isalnum():
            raise ProjectWorkspaceSyncError("Invalid snapshot identifier.")

        target = (self.snapshot_root / snapshot_id).resolve()

        try:
            target.relative_to(self.snapshot_root)
        except ValueError as exc:
            raise ProjectWorkspaceSyncError("Invalid snapshot path.") from exc

        if target.exists():
            shutil.rmtree(target)

        return True
