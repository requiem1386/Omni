import importlib.util
import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Toolchain:
    name: str
    available: bool
    executable: str = ""


class BuildEngine:
    """Detects Windows toolchains and creates allowlisted build plans.

    This module never executes generated code or build commands.
    """

    SUPPORTED_LANGUAGES = {
        "python": "python",
        "java": "java",
        "csharp": "csharp",
        "c#": "csharp",
        "cpp": "cpp",
        "c++": "cpp",
        "javascript": "javascript",
        "js": "javascript",
        "typescript": "typescript",
        "ts": "typescript",
    }

    TOOLCHAINS = {
        "python": ("python",),
        "pyinstaller": ("pyinstaller",),
        "dotnet": ("dotnet",),
        "java": ("java",),
        "javac": ("javac",),
        "jpackage": ("jpackage",),
        "cpp_msvc": ("cl",),
        "cmake": ("cmake",),
        "node": ("node",),
        "npm": ("npm",),
        "tsc": ("tsc",),
        "electron_builder": ("electron-builder",),
        "inno_setup": ("iscc",),
    }

    def __init__(self, which=None, module_exists=None, platform=None):
        self._which = which or shutil.which
        self._module_exists = module_exists or (
            lambda name: importlib.util.find_spec(name) is not None
        )
        self.platform = platform or sys.platform

    @classmethod
    def normalize_language(cls, language):
        if not isinstance(language, str) or not language.strip():
            raise ValueError("A programming language is required.")

        normalized = cls.SUPPORTED_LANGUAGES.get(language.strip().lower())
        if normalized is None:
            raise ValueError("Unsupported programming language.")
        return normalized

    @staticmethod
    def _existing_file(candidates):
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(candidate)
            if path.is_file():
                return str(path)
        return ""

    def _resolve_tool(self, key, command):
        executable = self._which(command) or ""

        if key == "python":
            executable = executable or sys.executable

        elif key == "pyinstaller" and not executable:
            if self._module_exists("PyInstaller"):
                executable = sys.executable

        elif key == "tsc" and not executable:
            if self._module_exists("typescript"):
                executable = "typescript module"

        elif key in {"java", "javac", "jpackage"} and not executable:
            filename = command + (".exe" if self.platform == "win32" else "")
            candidates = []

            java_home = os.environ.get("JAVA_HOME")
            if java_home:
                candidates.append(Path(java_home) / "bin" / filename)

            candidates.extend([
                Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.13.10002-hotspot\bin") / filename,
                Path(r"C:\Program Files\Java") / "bin" / filename,
            ])
            executable = self._existing_file(candidates)

        elif key == "cpp_msvc" and not executable:
            candidates = []
            roots = [
                Path(r"C:\BuildTools\VC\Tools\MSVC"),
                Path(r"C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC"),
            ]

            for root in roots:
                if root.is_dir():
                    for version in sorted(root.iterdir(), reverse=True):
                        candidates.append(
                            version / "bin" / "Hostx64" / "x64" / "cl.exe"
                        )

            executable = self._existing_file(candidates)

        elif key == "cmake" and not executable:
            executable = self._existing_file([
                Path(r"C:\Program Files\CMake\bin\cmake.exe"),
            ])

        elif key == "inno_setup" and not executable:
            executable = self._existing_file([
                Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
            ])

        return executable

    def _dotnet_sdk_available(self):
        roots = []

        dotnet_root = os.environ.get("DOTNET_ROOT")
        if dotnet_root:
            roots.append(Path(dotnet_root) / "sdk")

        roots.extend([
            Path(r"C:\Program Files\dotnet\sdk"),
            Path(r"C:\Program Files (x86)\dotnet\sdk"),
        ])

        return any(
            root.is_dir() and any(child.is_dir() for child in root.iterdir())
            for root in roots
        )

    def detect_toolchains(self):
        detected = {}

        for key, definition in self.TOOLCHAINS.items():
            executable = self._resolve_tool(key, definition[0])
            detected[key] = Toolchain(
                name=key,
                available=bool(executable),
                executable=executable,
            )

        detected["dotnet_sdk"] = Toolchain(
            name="dotnet_sdk",
            available=self._dotnet_sdk_available(),
            executable=(
                str(Path(r"C:\Program Files\dotnet\sdk"))
                if self._dotnet_sdk_available()
                else ""
            ),
        )

        return {
            key: asdict(value)
            for key, value in detected.items()
        }

    @staticmethod
    def _safe_relative_path(value, suffixes=None):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("A valid relative project path is required.")

        path = Path(value)

        if (
            path.is_absolute()
            or ".." in path.parts
            or "\x00" in value
            or ":" in value
            or "\\" in value
        ):
            raise ValueError("Unsafe project path.")

        if suffixes and path.suffix.lower() not in suffixes:
            raise ValueError("The entrypoint extension does not match the language.")

        return path.as_posix()

    @staticmethod
    def _plan(language, available, commands=None, reason="", output=""):
        return {
            "language": language,
            "platform": "windows",
            "target": "exe",
            "available": available,
            "commands": commands or [],
            "output": output,
            "reason": reason,
            "execution_enabled": False,
        }

    def create_windows_exe_plan(self, language, entrypoint):
        language = self.normalize_language(language)
        tools = self.detect_toolchains()

        suffixes = {
            "python": {".py"},
            "java": {".java", ".jar"},
            "csharp": {".csproj"},
            "cpp": {".cpp", ".cc", ".cxx", ".c"},
            "javascript": {".js", ".mjs", ".cjs"},
            "typescript": {".ts"},
        }

        entrypoint = self._safe_relative_path(
            entrypoint,
            suffixes=suffixes[language],
        )

        if self.platform != "win32":
            return self._plan(
                language,
                False,
                reason="Windows EXE builds require a Windows build worker.",
            )

        if language == "python":
            if not tools["pyinstaller"]["available"]:
                return self._plan(
                    language, False, reason="PyInstaller is not installed."
                )

            return self._plan(
                language,
                True,
                commands=[[
                    sys.executable, "-m", "PyInstaller",
                    "--noconfirm", "--clean", "--onefile",
                    "--name", "OmniAIApp", entrypoint,
                ]],
                output="dist/OmniAIApp.exe",
            )

        if language == "csharp":
            if not tools["dotnet_sdk"]["available"]:
                return self._plan(
                    language, False, reason=".NET SDK is not installed."
                )

            return self._plan(
                language,
                True,
                commands=[[
                    tools["dotnet"]["executable"] or "dotnet",
                    "publish", entrypoint,
                    "-c", "Release",
                    "-r", "win-x64",
                    "--self-contained", "true",
                    "/p:PublishSingleFile=true",
                ]],
                output="publish/OmniAIApp.exe",
            )

        if language == "java":
            if not (
                tools["javac"]["available"]
                and tools["jpackage"]["available"]
            ):
                return self._plan(
                    language,
                    False,
                    reason="A full JDK with javac and jpackage is required.",
                )

            return self._plan(
                language,
                False,
                reason=(
                    "Java packaging requires validated main-class, module, "
                    "and application metadata."
                ),
            )

        if language == "cpp":
            if not tools["cpp_msvc"]["available"]:
                return self._plan(
                    language,
                    False,
                    reason="A supported Windows C++ compiler was not detected.",
                )

            if not tools["cmake"]["available"]:
                return self._plan(
                    language,
                    False,
                    reason="CMake is required for the supported C++ build workflow.",
                )

            return self._plan(
                language,
                False,
                reason=(
                    "C++ compiler and CMake are available. A validated "
                    "CMake project configuration is required before building."
                ),
            )

        if language in {"javascript", "typescript"}:
            if not tools["node"]["available"]:
                return self._plan(
                    language, False, reason="Node.js is not installed."
                )

            if language == "typescript" and not tools["tsc"]["available"]:
                return self._plan(
                    language, False, reason="TypeScript compiler is not installed."
                )

            return self._plan(
                language,
                False,
                reason=(
                    "Node.js packaging requires validated package metadata, "
                    "dependency analysis, and a supported packaging adapter."
                ),
            )

        raise ValueError("Unsupported programming language.")


    def create_windows_installer_plan(
        self,
        exe_path="dist/OmniAIApp.exe",
        script_path="installer/OmniAIApp.iss",
    ):
        exe_path = self._safe_relative_path(
            exe_path,
            suffixes={".exe"},
        )
        script_path = self._safe_relative_path(
            script_path,
            suffixes={".iss"},
        )

        unavailable = {
            "language": "python",
            "platform": "windows",
            "target": "installer",
            "available": False,
            "commands": [],
            "output": "dist/OmniAISetup.exe",
            "reason": "",
            "execution_enabled": False,
            "exe_input": exe_path,
            "script": script_path,
        }

        if self.platform != "win32":
            unavailable["reason"] = (
                "Windows installer builds require an isolated Windows build worker."
            )
            return unavailable

        tools = self.detect_toolchains()
        inno = tools["inno_setup"]

        if not inno["available"]:
            unavailable["reason"] = "Inno Setup compiler (ISCC) is not installed."
            return unavailable

        return {
            **unavailable,
            "available": True,
            "commands": [[
                inno["executable"],
                script_path,
                f"/DAppExe={exe_path}",
            ]],
            "reason": (
                "Inno Setup is available. A trusted installer script and "
                "a completed Windows EXE are required before execution."
            ),
        }
