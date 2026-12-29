from unittest import TestCase
from unittest.mock import patch

from ai_engine.software_engineering.build_engine import BuildEngine


class BuildEngineTests(TestCase):

    def setUp(self):
        self.engine = BuildEngine(
            which=lambda command: None,
            module_exists=lambda name: False,
            platform="win32",
        )

    def test_normalizes_all_six_supported_languages(self):
        cases = {
            "Python": "python",
            "Java": "java",
            "C#": "csharp",
            "C++": "cpp",
            "JavaScript": "javascript",
            "TypeScript": "typescript",
            "JS": "javascript",
            "TS": "typescript",
        }

        for source, expected in cases.items():
            with self.subTest(language=source):
                self.assertEqual(
                    self.engine.normalize_language(source),
                    expected,
                )

    def test_rejects_go(self):
        with self.assertRaises(ValueError):
            self.engine.normalize_language("Go")

    def test_rejects_rust(self):
        with self.assertRaises(ValueError):
            self.engine.normalize_language("Rust")

    def test_rejects_unsupported_language(self):
        with self.assertRaises(ValueError):
            self.engine.normalize_language("Ruby")

    def test_rejects_empty_language(self):
        with self.assertRaises(ValueError):
            self.engine.normalize_language(" ")

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            self.engine.create_windows_exe_plan(
                "Python", "../outside.py"
            )

    def test_rejects_absolute_path(self):
        with self.assertRaises(ValueError):
            self.engine.create_windows_exe_plan(
                "Python", "C:/outside.py"
            )

    def test_rejects_wrong_entrypoint_extension(self):
        with self.assertRaises(ValueError):
            self.engine.create_windows_exe_plan(
                "Python", "main.js"
            )

    def test_rejects_windows_path_separator(self):
        with self.assertRaises(ValueError):
            self.engine.create_windows_exe_plan(
                "Python", "src\\main.py"
            )

    def test_requires_windows_worker(self):
        engine = BuildEngine(
            which=lambda command: None,
            module_exists=lambda name: False,
            platform="linux",
        )

        result = engine.create_windows_exe_plan(
            "Python", "main.py"
        )

        self.assertFalse(result["available"])
        self.assertIn("Windows build worker", result["reason"])

    def test_python_plan_uses_pyinstaller(self):
        engine = BuildEngine(
            which=lambda command: None,
            module_exists=lambda name: name == "PyInstaller",
            platform="win32",
        )

        result = engine.create_windows_exe_plan(
            "Python", "main.py"
        )

        self.assertTrue(result["available"])
        self.assertEqual(
            result["commands"][0][1:3],
            ["-m", "PyInstaller"],
        )
        self.assertEqual(result["output"], "dist/OmniAIApp.exe")
        self.assertFalse(result["execution_enabled"])

    def test_csharp_plan_requires_sdk(self):
        engine = BuildEngine(
            which=lambda command: (
                "dotnet.exe" if command == "dotnet" else None
            ),
            module_exists=lambda name: False,
            platform="win32",
        )

        with patch.object(engine, "_dotnet_sdk_available", return_value=False):
            result = engine.create_windows_exe_plan(
                "C#", "App.csproj"
            )

        self.assertFalse(result["available"])
        self.assertIn(".NET SDK", result["reason"])

    def test_csharp_plan_uses_dotnet_sdk(self):
        engine = BuildEngine(
            which=lambda command: (
                "dotnet.exe" if command == "dotnet" else None
            ),
            module_exists=lambda name: False,
            platform="win32",
        )

        with patch.object(engine, "_dotnet_sdk_available", return_value=True):
            result = engine.create_windows_exe_plan(
                "C#", "App.csproj"
            )

        self.assertTrue(result["available"])
        self.assertEqual(result["commands"][0][0], "dotnet.exe")
        self.assertIn("--self-contained", result["commands"][0])
        self.assertFalse(result["execution_enabled"])

    def test_java_requires_validated_metadata(self):
        result = self.engine.create_windows_exe_plan(
            "Java", "Main.java"
        )

        self.assertFalse(result["available"])
        self.assertFalse(result["execution_enabled"])

    def test_cpp_requires_project_configuration(self):
        result = self.engine.create_windows_exe_plan(
            "C++", "main.cpp"
        )

        self.assertFalse(result["available"])
        self.assertFalse(result["execution_enabled"])

    def test_detects_expected_toolchain_keys(self):
        tools = self.engine.detect_toolchains()

        expected = {
            "python",
            "pyinstaller",
            "dotnet",
            "dotnet_sdk",
            "java",
            "javac",
            "jpackage",
            "cpp_msvc",
            "cmake",
            "node",
            "npm",
            "tsc",
            "electron_builder",
            "inno_setup",
        }

        self.assertTrue(expected.issubset(tools.keys()))
        self.assertNotIn("go", tools)

    def test_detection_does_not_execute_tools(self):
        calls = []

        def fake_which(command):
            calls.append(command)
            return None

        engine = BuildEngine(
            which=fake_which,
            module_exists=lambda name: False,
            platform="win32",
        )

        tools = engine.detect_toolchains()

        self.assertTrue(calls)
        self.assertIn("python", tools)
        self.assertNotIn("go", tools)


    def test_installer_plan_requires_isolated_windows_worker(self):
        engine = BuildEngine(
            which=lambda command: None,
            module_exists=lambda name: False,
            platform="linux",
        )

        result = engine.create_windows_installer_plan()

        self.assertFalse(result["available"])
        self.assertFalse(result["execution_enabled"])
        self.assertIn("isolated Windows build worker", result["reason"])

    def test_installer_plan_requires_inno_setup(self):
        with patch.object(
            self.engine,
            "detect_toolchains",
            return_value={
                "inno_setup": {
                    "available": False,
                    "executable": "",
                }
            },
        ):
            result = self.engine.create_windows_installer_plan()

        self.assertFalse(result["available"])
        self.assertFalse(result["execution_enabled"])
        self.assertIn("ISCC", result["reason"])

    def test_installer_plan_uses_inno_setup_command(self):
        with patch.object(
            self.engine,
            "detect_toolchains",
            return_value={
                "inno_setup": {
                    "available": True,
                    "executable": "ISCC.exe",
                }
            },
        ):
            result = self.engine.create_windows_installer_plan(
                exe_path="dist/MyApp.exe",
                script_path="installer/MyApp.iss",
            )

        self.assertTrue(result["available"])
        self.assertFalse(result["execution_enabled"])
        self.assertEqual(result["target"], "installer")
        self.assertEqual(result["output"], "dist/OmniAISetup.exe")
        self.assertEqual(
            result["commands"],
            [[
                "ISCC.exe",
                "installer/MyApp.iss",
                "/DAppExe=dist/MyApp.exe",
            ]],
        )

    def test_installer_plan_rejects_unsafe_paths(self):
        invalid_cases = (
            {"exe_path": "../outside.exe"},
            {"script_path": "../outside.iss"},
            {"exe_path": "C:/outside.exe"},
            {"script_path": "C:/outside.iss"},
        )

        for kwargs in invalid_cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.engine.create_windows_installer_plan(**kwargs)

    def test_installer_plan_rejects_wrong_extensions(self):
        invalid_cases = (
            {"exe_path": "dist/app.py"},
            {"script_path": "installer/setup.txt"},
        )

        for kwargs in invalid_cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.engine.create_windows_installer_plan(**kwargs)


if __name__ == "__main__":
    import unittest
    unittest.main()
