import json
from unittest import TestCase
from unittest.mock import Mock

from ai_engine.software_engineering.code_generator import (
    CodeGenerationError,
    CodeGenerationService,
)


class CodeGenerationValidationTests(TestCase):

    def test_valid_path_is_accepted(self):
        self.assertEqual(
            CodeGenerationService._validate_path("src/main.py"),
            "src/main.py",
        )

    def test_path_traversal_is_rejected(self):
        invalid_paths = [
            "../secret.txt",
            "src/../../secret.txt",
            "/etc/passwd",
            "C:/Windows/test.txt",
            "src//main.py",
            "src/./main.py",
            "src\\main.py",
        ]

        for path in invalid_paths:
            with self.subTest(path=path):
                with self.assertRaises(CodeGenerationError):
                    CodeGenerationService._validate_path(path)

    def test_sensitive_paths_are_rejected(self):
        invalid_paths = [
            ".env",
            ".env.local",
            "config/.env.production",
            "id_rsa",
            "keys/id_ed25519",
            "credentials.json",
            "secrets.json",
            "service-account.json",
            "private.pem",
            "private.key",
            "certificate.p12",
            "certificate.pfx",
        ]

        for path in invalid_paths:
            with self.subTest(path=path):
                with self.assertRaises(CodeGenerationError):
                    CodeGenerationService._validate_path(path)

    def test_restricted_directories_are_rejected(self):
        for path in [
            ".git/config",
            ".ssh/config",
            "__pycache__/module.pyc",
        ]:
            with self.subTest(path=path):
                with self.assertRaises(CodeGenerationError):
                    CodeGenerationService._validate_path(path)

    def test_windows_reserved_names_are_rejected(self):
        for path in ["CON.txt", "NUL", "folder/COM1.log", "LPT9"]:
            with self.subTest(path=path):
                with self.assertRaises(CodeGenerationError):
                    CodeGenerationService._validate_path(path)

    def test_duplicate_paths_are_rejected_case_insensitively(self):
        result = {
            "summary": "Test project",
            "files": [
                {"path": "src/Main.py", "content": "print('one')"},
                {"path": "src/main.py", "content": "print('two')"},
            ],
        }

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_result(result)

    def test_empty_file_is_rejected(self):
        result = {
            "summary": "Test project",
            "files": [
                {"path": "README.md", "content": "   "},
            ],
        }

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_result(result)

    def test_file_size_limit_is_enforced(self):
        result = {
            "summary": "Test project",
            "files": [
                {
                    "path": "large.txt",
                    "content": "x" * (
                        CodeGenerationService.MAX_FILE_SIZE + 1
                    ),
                },
            ],
        }

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_result(result)

    def test_total_project_size_limit_is_enforced(self):
        original_limit = CodeGenerationService.MAX_FILE_SIZE
        original_total = CodeGenerationService.MAX_TOTAL_SIZE

        try:
            CodeGenerationService.MAX_FILE_SIZE = 8
            CodeGenerationService.MAX_TOTAL_SIZE = 10

            result = {
                "summary": "Test project",
                "files": [
                    {"path": "a.txt", "content": "123456"},
                    {"path": "b.txt", "content": "123456"},
                ],
            }

            with self.assertRaises(CodeGenerationError):
                CodeGenerationService._validate_result(result)

        finally:
            CodeGenerationService.MAX_FILE_SIZE = original_limit
            CodeGenerationService.MAX_TOTAL_SIZE = original_total

    def test_valid_result_contains_file_metadata(self):
        result = CodeGenerationService._validate_result({
            "summary": " Valid project ",
            "files": [
                {"path": "main.py", "content": "print('hello')"},
                {"path": "README.md", "content": "# Demo"},
            ],
        })

        self.assertTrue(result["validated"])
        self.assertEqual(result["summary"], "Valid project")
        self.assertEqual(result["file_count"], 2)
        self.assertEqual(result["total_size"], 20)
        self.assertEqual(result["files"][0]["size"], 14)

    def test_missing_root_main_py_is_rejected(self):
        result = {
            "summary": "Project without runtime entrypoint",
            "files": [
                {"path": "README.md", "content": "# Demo"},
                {"path": "src/app.py", "content": "print('hello')"},
            ],
        }

        with self.assertRaisesRegex(
            CodeGenerationError,
            "main.py",
        ):
            CodeGenerationService._validate_result(result)

    def test_custom_python_entrypoint_is_accepted(self):
        result = {
            "summary": "Project with custom entrypoint",
            "files": [
                {"path": "src/app.py", "content": "print('hello')"},
                {"path": "README.md", "content": "# Demo"},
            ],
        }

        validated = CodeGenerationService._validate_result(
            result,
            entrypoint="src/app.py",
        )

        self.assertEqual(validated["file_count"], 2)
        self.assertEqual(validated["files"][0]["path"], "src/app.py")

    def test_missing_custom_python_entrypoint_is_rejected(self):
        result = {
            "summary": "Project without declared entrypoint",
            "files": [
                {"path": "main.py", "content": "print('hello')"},
                {"path": "README.md", "content": "# Demo"},
            ],
        }

        with self.assertRaisesRegex(CodeGenerationError, "src/app.py"):
            CodeGenerationService._validate_result(
                result,
                entrypoint="src/app.py",
            )

    def test_invalid_python_syntax_is_rejected(self):
        result = {
            "summary": "Invalid Python project",
            "files": [
                {
                    "path": "main.py",
                    "content": "def broken(:\\n    pass",
                },
            ],
        }

        with self.assertRaisesRegex(
            CodeGenerationError,
            "Invalid Python syntax",
        ):
            CodeGenerationService._validate_result(result)

    def test_duplicate_argparse_options_are_rejected(self):
        result = {
            "summary": "Calculator",
            "files": [
                {
                    "path": "main.py",
                    "content": (
                        "import argparse\n"
                        "parser = argparse.ArgumentParser()\n"
                        "parser.add_argument('--operand2', '-b')\n"
                        "parser.add_argument('--batch', '-b', action='store_true')\n"
                    ),
                },
            ],
        }

        with self.assertRaisesRegex(
            CodeGenerationError,
            "Duplicate argparse option",
        ):
            CodeGenerationService._validate_result(result)

    def test_context_excludes_unapproved_fields(self):
        context = CodeGenerationService._sanitize_context({
            "project_name": "Demo",
            "description": "Example",
            "api_key": "DO_NOT_INCLUDE",
            "password": "DO_NOT_INCLUDE",
            "unknown_field": "DO_NOT_INCLUDE",
        })

        self.assertEqual(context["project_name"], "Demo")
        self.assertEqual(context["description"], "Example")
        self.assertNotIn("api_key", context)
        self.assertNotIn("password", context)
        self.assertNotIn("unknown_field", context)

    def test_context_rejects_sensitive_file_paths(self):
        context = CodeGenerationService._sanitize_context({
            "relevant_files": {
                "main.py": "print('hello')",
                ".env": "SECRET=value",
                "../outside.txt": "secret",
                "keys/private.pem": "PRIVATE KEY",
            },
        })

        self.assertIn("main.py", context["relevant_files"])
        self.assertNotIn(".env", context["relevant_files"])
        self.assertNotIn("../outside.txt", context["relevant_files"])
        self.assertNotIn("keys/private.pem", context["relevant_files"])

    def test_context_byte_limit_is_enforced_for_unicode(self):
        original_limit = CodeGenerationService.MAX_CONTEXT_SIZE

        try:
            CodeGenerationService.MAX_CONTEXT_SIZE = 3

            context = CodeGenerationService._sanitize_context({
                "relevant_files": {
                    "unicode.txt": "سلام",
                },
            })

            total_bytes = sum(
                len(content.encode("utf-8"))
                for content in context["relevant_files"].values()
            )

            self.assertLessEqual(total_bytes, 3)

        finally:
            CodeGenerationService.MAX_CONTEXT_SIZE = original_limit


class CodeGenerationServiceTests(TestCase):

    def test_generate_returns_validated_project(self):
        response = json.dumps({
            "summary": "A small Python project",
            "files": [
                {
                    "path": "main.py",
                    "content": "print('hello')",
                },
            ],
        })

        router = Mock()
        router.generate.return_value = response

        service = CodeGenerationService(router=router)

        result = service.generate(
            goal="Create a Python hello world application",
            project_context={
                "project_name": "Hello",
                "unknown_secret": "SHOULD_NOT_REACH_PROMPT",
            },
            constraints=["Use Python"],
            provider_name="test-provider",
        )

        self.assertTrue(result["validated"])
        self.assertEqual(result["file_count"], 1)
        self.assertEqual(result["files"][0]["path"], "main.py")

        router.generate.assert_called_once()

        call = router.generate.call_args
        self.assertEqual(call.kwargs["provider_name"], "test-provider")
        self.assertIn("Hello", call.kwargs["prompt"])
        self.assertNotIn(
            "SHOULD_NOT_REACH_PROMPT",
            call.kwargs["prompt"],
        )

    def test_generate_retries_invalid_response(self):
        valid_response = json.dumps({
            "summary": "Recovered project",
            "files": [
                {"path": "main.py", "content": "print('ok')"},
            ],
        })

        router = Mock()
        router.generate.side_effect = [
            "not valid json",
            valid_response,
        ]

        service = CodeGenerationService(router=router)
        result = service.generate(goal="Create a Python application")

        self.assertTrue(result["validated"])
        self.assertEqual(result["summary"], "Recovered project")
        self.assertEqual(router.generate.call_count, 2)

    def test_generate_rejects_empty_goal_without_calling_router(self):
        router = Mock()
        service = CodeGenerationService(router=router)

        with self.assertRaises(CodeGenerationError):
            service.generate(goal="   ")

        router.generate.assert_not_called()

    def test_generate_rejects_invalid_constraints(self):
        router = Mock()
        service = CodeGenerationService(router=router)

        with self.assertRaises(CodeGenerationError):
            service.generate(
                goal="Create an application",
                constraints="not-a-list",
            )

        router.generate.assert_not_called()

    def test_generate_fails_after_two_invalid_responses(self):
        router = Mock()
        router.generate.return_value = "invalid response"

        service = CodeGenerationService(router=router)

        with self.assertRaises(CodeGenerationError):
            service.generate(goal="Create an application")

        self.assertEqual(router.generate.call_count, 2)


