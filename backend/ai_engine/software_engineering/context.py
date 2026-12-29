from __future__ import annotations

from pathlib import Path
from typing import Any

from projects.models import Project
from projects.services.filesystem_service import WorkspaceFileSystem

from .schemas import ProjectContext


class ProjectContextBuilder:
    MAX_FILES = 500
    MAX_FILE_SIZE = 256 * 1024
    MAX_TOTAL_CONTEXT_SIZE = 2 * 1024 * 1024

    IGNORED_DIRECTORIES = {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        ".next",
        "dist",
        "build",
        ".idea",
        ".vscode",
    }

    IGNORED_FILES = {
        ".env",
        ".env.local",
        ".env.production",
        "id_rsa",
        "id_ed25519",
    }

    def build(
        self,
        project: Project,
        include_file_contents: bool = False,
    ) -> ProjectContext:
        root = Path(WorkspaceFileSystem.project_root(project)).resolve()

        context = ProjectContext(
            project_id=str(project.id),
            project_name=project.name,
            project_root=str(root),
            description=project.description,
        )

        files = self._discover_files(root)
        context.project_structure = [
            path.relative_to(root).as_posix()
            for path in files
        ]

        context.detected_languages = self._detect_languages(files)
        context.detected_frameworks = self._detect_frameworks(files)

        if include_file_contents:
            context.relevant_files = self._read_relevant_files(root, files)

        return context

    def _discover_files(self, root: Path) -> list[Path]:
        discovered: list[Path] = []

        if not root.exists() or not root.is_dir():
            return discovered

        for current, directories, filenames in __import__("os").walk(
            root,
            followlinks=False,
        ):
            current_path = Path(current)

            directories[:] = [
                name
                for name in directories
                if name not in self.IGNORED_DIRECTORIES
                and not (current_path / name).is_symlink()
            ]

            for filename in filenames:
                if filename in self.IGNORED_FILES:
                    continue

                file_path = current_path / filename

                try:
                    resolved = file_path.resolve(strict=True)
                    resolved.relative_to(root)
                    if not file_path.is_symlink() and resolved.is_file():
                        discovered.append(resolved)
                except (OSError, ValueError, RuntimeError):
                    continue

                if len(discovered) >= self.MAX_FILES:
                    return discovered

        return discovered

    def _read_relevant_files(
        self,
        root: Path,
        files: list[Path],
    ) -> dict[str, str]:
        result: dict[str, str] = {}
        total_size = 0

        priority_names = {
            "readme.md",
            "pyproject.toml",
            "requirements.txt",
            "package.json",
            "tsconfig.json",
            "manage.py",
            "dockerfile",
            "compose.yaml",
            "docker-compose.yml",
        }

        ordered_files = sorted(
            files,
            key=lambda path: (
                path.name.lower() not in priority_names,
                len(path.relative_to(root).parts),
                path.as_posix(),
            ),
        )

        for file_path in ordered_files:
            try:
                size = file_path.stat().st_size

                if size > self.MAX_FILE_SIZE:
                    continue

                if total_size + size > self.MAX_TOTAL_CONTEXT_SIZE:
                    break

                content = file_path.read_text(encoding="utf-8")
                relative_path = file_path.relative_to(root).as_posix()

                result[relative_path] = content
                total_size += size

            except (OSError, UnicodeDecodeError, ValueError):
                continue

        return result

    @staticmethod
    def _detect_languages(files: list[Path]) -> list[str]:
        extensions = {
            ".py": "Python",
            ".js": "JavaScript",
            ".jsx": "JavaScript",
            ".ts": "TypeScript",
            ".tsx": "TypeScript",
            ".java": "Java",
            ".kt": "Kotlin",
            ".go": "Go",
            ".rs": "Rust",
            ".c": "C",
            ".h": "C",
            ".cpp": "C++",
            ".cs": "C#",
            ".php": "PHP",
            ".rb": "Ruby",
            ".swift": "Swift",
            ".dart": "Dart",
            ".html": "HTML",
            ".css": "CSS",
            ".scss": "SCSS",
            ".sql": "SQL",
        }

        return sorted({
            extensions[path.suffix.lower()]
            for path in files
            if path.suffix.lower() in extensions
        })

    @staticmethod
    def _detect_frameworks(files: list[Path]) -> list[str]:
        names = {path.name.lower() for path in files}
        frameworks: set[str] = set()

        if "manage.py" in names:
            frameworks.add("Django")

        if "package.json" in names:
            frameworks.add("Node.js")

        if "next.config.js" in names or "next.config.ts" in names:
            frameworks.add("Next.js")

        if "vite.config.ts" in names or "vite.config.js" in names:
            frameworks.add("Vite")

        if "requirements.txt" in names or "pyproject.toml" in names:
            frameworks.add("Python")

        if "cargo.toml" in names:
            frameworks.add("Rust")

        if "go.mod" in names:
            frameworks.add("Go")

        return sorted(frameworks)
