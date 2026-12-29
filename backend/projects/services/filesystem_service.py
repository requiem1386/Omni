import os
import re
import tempfile
from pathlib import Path, PureWindowsPath

from django.conf import settings

from projects.models import Project


class WorkspacePathError(ValueError):
    """Raised when a requested path is invalid or escapes its project."""


class WorkspaceFileError(ValueError):
    """Raised when a file operation cannot safely be completed."""


class WorkspaceFileSystem:
    MAX_FILE_BYTES = 1_048_576  # 1 MiB
    MAX_PATH_LENGTH = 500
    MAX_DIRECTORY_ITEMS = 500

    WINDOWS_RESERVED_NAMES = {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }

    @classmethod
    def project_root(cls, project):
        if not isinstance(project, Project):
            raise TypeError("A Project instance is required.")

        root = (
            Path(settings.BASE_DIR)
            / "user_workspaces"
            / str(project.workspace_id)
            / str(project.id)
        ).resolve()

        root.mkdir(parents=True, exist_ok=True)
        return root

    @classmethod
    def _validate_relative_path(cls, relative_path, allow_root=False):
        if not isinstance(relative_path, str):
            raise WorkspacePathError("Path must be a string.")

        if len(relative_path) > cls.MAX_PATH_LENGTH:
            raise WorkspacePathError("Path is too long.")

        raw = relative_path.strip()
        if not raw:
            if allow_root:
                return ()
            raise WorkspacePathError("A relative path is required.")

        # Treat both slash styles consistently on Windows and reject absolute paths.
        if raw.startswith(("/", "\\")) or PureWindowsPath(raw).is_absolute():
            raise WorkspacePathError("Absolute paths are not allowed.")

        windows_path = PureWindowsPath(raw)
        if windows_path.drive or windows_path.root:
            raise WorkspacePathError("Drive-qualified paths are not allowed.")

        normalized = raw.replace("\\", "/")
        parts = normalized.split("/")

        for part in parts:
            if part in ("", ".", ".."):
                raise WorkspacePathError("Invalid path segment.")
            if any(ord(char) < 32 for char in part):
                raise WorkspacePathError("Control characters are not allowed.")
            if any(char in '<>:"|?*' for char in part):
                raise WorkspacePathError("Path contains an invalid character.")
            if part.endswith((".", " ")):
                raise WorkspacePathError("Path segments cannot end with dot or space.")
            stem = part.split(".", 1)[0].upper()
            if stem in cls.WINDOWS_RESERVED_NAMES:
                raise WorkspacePathError("Reserved Windows filename.")

        return tuple(parts)

    @classmethod
    def _resolve(cls, project, relative_path, allow_root=False):
        root = cls.project_root(project)
        parts = cls._validate_relative_path(relative_path, allow_root=allow_root)
        candidate = root.joinpath(*parts).resolve()

        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise WorkspacePathError("Path escapes the project workspace.") from exc

        return root, candidate

    @classmethod
    def create_directory(cls, project, relative_path):
        root, target = cls._resolve(project, relative_path)
        if target.exists() and not target.is_dir():
            raise WorkspaceFileError("A file already exists at this path.")
        target.mkdir(parents=True, exist_ok=True)

        # Re-resolve after creation to detect a redirected directory.
        _, verified = cls._resolve(project, relative_path)
        if verified != target or not verified.is_dir():
            raise WorkspacePathError("Directory path changed during operation.")

        return {
            "status": "success",
            "path": target.relative_to(root).as_posix(),
            "created": True,
        }

    @classmethod
    def list_directory(cls, project, relative_path=""):
        root, target = cls._resolve(project, relative_path, allow_root=True)
        if not target.exists() or not target.is_dir():
            raise WorkspaceFileError("Directory does not exist.")

        items = []
        children = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))

        for child in children[:cls.MAX_DIRECTORY_ITEMS]:
            try:
                resolved_child = child.resolve()
                resolved_child.relative_to(root)
            except (ValueError, OSError):
                # Never expose entries whose symlink target leaves the project.
                continue

            is_directory = resolved_child.is_dir()
            item = {
                "name": child.name,
                "path": child.relative_to(root).as_posix(),
                "type": "directory" if is_directory else "file",
            }
            if not is_directory and resolved_child.is_file():
                item["size"] = resolved_child.stat().st_size
            items.append(item)

        return {
            "status": "success",
            "path": "" if target == root else target.relative_to(root).as_posix(),
            "items": items,
            "truncated": len(children) > cls.MAX_DIRECTORY_ITEMS,
        }

    @classmethod
    def read_file(cls, project, relative_path):
        root, target = cls._resolve(project, relative_path)
        if not target.exists() or not target.is_file():
            raise WorkspaceFileError("File does not exist.")

        size = target.stat().st_size
        if size > cls.MAX_FILE_BYTES:
            raise WorkspaceFileError("File exceeds the 1 MiB read limit.")

        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceFileError("Only UTF-8 text files are supported.") from exc

        return {
            "status": "success",
            "path": target.relative_to(root).as_posix(),
            "content": content,
            "size": size,
        }

    @classmethod
    def create_file(cls, project, relative_path, content=""):
        if not isinstance(content, str):
            raise WorkspaceFileError("File content must be text.")

        try:
            encoded = content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise WorkspaceFileError("Content cannot be encoded as UTF-8.") from exc

        if len(encoded) > cls.MAX_FILE_BYTES:
            raise WorkspaceFileError("File exceeds the 1 MiB write limit.")

        root, target = cls._resolve(project, relative_path)
        parent = target.parent

        if not parent.exists() or not parent.is_dir():
            raise WorkspaceFileError("Parent directory does not exist.")

        # Re-resolve before the exclusive create operation.
        _, verified_target = cls._resolve(project, relative_path)
        if verified_target != target:
            raise WorkspacePathError("Destination changed during operation.")

        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)

        try:
            descriptor = os.open(str(target), flags, 0o600)
        except FileExistsError as exc:
            raise WorkspaceFileError("A file or directory already exists at this path.") from exc

        try:
            with os.fdopen(descriptor, "wb") as file_handle:
                file_handle.write(encoded)
                file_handle.flush()
                os.fsync(file_handle.fileno())
        except Exception:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        return {
            "status": "success",
            "path": target.relative_to(root).as_posix(),
            "size": len(encoded),
            "created": True,
        }

    @classmethod
    def write_file(cls, project, relative_path, content):
        if not isinstance(content, str):
            raise WorkspaceFileError("File content must be text.")

        try:
            encoded = content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise WorkspaceFileError("Content cannot be encoded as UTF-8.") from exc

        if len(encoded) > cls.MAX_FILE_BYTES:
            raise WorkspaceFileError("File exceeds the 1 MiB write limit.")

        root, target = cls._resolve(project, relative_path)
        parent = target.parent

        if not parent.exists() or not parent.is_dir():
            raise WorkspaceFileError("Parent directory does not exist.")

        if target.exists() and target.is_dir():
            raise WorkspaceFileError("A directory already exists at this path.")

        # Recheck the destination immediately before writing.
        _, verified_target = cls._resolve(project, relative_path)
        if verified_target != target:
            raise WorkspacePathError("Destination changed during operation.")

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=".omni-tmp-",
                suffix=".tmp",
                dir=str(parent),
                delete=False,
            ) as temp_file:
                temp_file.write(encoded)
                temp_file.flush()
                os.fsync(temp_file.fileno())
                temp_path = Path(temp_file.name)

            # The temporary file is created in the validated parent directory.
            os.replace(temp_path, target)
            temp_path = None
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

        return {
            "status": "success",
            "path": target.relative_to(root).as_posix(),
            "size": len(encoded),
            "created": True,
        }
