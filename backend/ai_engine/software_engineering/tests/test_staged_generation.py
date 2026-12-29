import json
from unittest import TestCase
from unittest.mock import Mock

from ai_engine.software_engineering.code_generator import (
    CodeGenerationError,
    CodeGenerationService,
)


def make_plan(runtime="node"):
    files = [
        {
            "path": "src/main.ts",
            "purpose": "Application entry point",
            "depends_on": ["src/service.ts"],
        },
        {
            "path": "src/service.ts",
            "purpose": "Application service",
            "depends_on": [],
        },
        {
            "path": "src/config.ts",
            "purpose": "Application configuration",
            "depends_on": [],
        },
        {
            "path": "README.md",
            "purpose": "Project documentation",
            "depends_on": [],
        },
    ]

    return {
        "summary": "A complete application",
        "target": {
            "platform": "web",
            "runtime": runtime,
            "language": "TypeScript" if runtime == "node" else "Python",
            "framework": "Next.js" if runtime == "node" else "none",
        },
        "architecture": "Modular application",
        "entrypoint": "src/main.ts" if runtime == "node" else "main.py",
        "run_args": [],
        "stdin": "",
        "dependencies": [],
        "files": files if runtime == "node" else [
            {
                "path": "main.py",
                "purpose": "Application entry point",
                "depends_on": [],
            }
        ],
        "test_strategy": "Automated tests",
        "test_command": "",
        "build_strategy": "Production build",
        "build_command": "",
    }


def batch_response(paths):
    return json.dumps({
        "files": [
            {
                "path": path,
                "content": f"// Complete contents of {path}\nexport {{}};\n",
            }
            for path in paths
        ]
    })


class StagedBatchValidationTests(TestCase):
    def test_accepts_exact_batch(self):
        result = CodeGenerationService._validate_staged_batch(
            {
                "files": [
                    {"path": "b.py", "content": "print('b')"},
                    {"path": "a.py", "content": "print('a')"},
                ]
            },
            ["a.py", "b.py"],
        )

        self.assertEqual(
            [item["path"] for item in result],
            ["a.py", "b.py"],
        )

    def test_rejects_missing_file(self):
        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_staged_batch(
                {"files": [{"path": "a.py", "content": "print('a')"}]},
                ["a.py", "b.py"],
            )

    def test_rejects_unexpected_file(self):
        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_staged_batch(
                {"files": [{"path": "outside.py", "content": "print('x')"}]},
                ["a.py"],
            )

    def test_rejects_duplicate_file(self):
        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_staged_batch(
                {
                    "files": [
                        {"path": "a.py", "content": "print('a')"},
                        {"path": "A.py", "content": "print('b')"},
                    ]
                },
                ["a.py", "A.py"],
            )

    def test_rejects_empty_file(self):
        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_staged_batch(
                {"files": [{"path": "a.py", "content": "  "}]},
                ["a.py"],
            )

    def test_accepts_empty_python_init_file(self):
        result = CodeGenerationService._validate_staged_batch(
            {
                "files": [
                    {"path": "tests/__init__.py", "content": ""}
                ]
            },
            ["tests/__init__.py"],
        )

        self.assertEqual(result[0]["path"], "tests/__init__.py")
        self.assertEqual(result[0]["content"], "")


class StagedGenerationTests(TestCase):
    def test_generates_non_python_project_in_batches(self):
        plan = make_plan()
        router = Mock()
        router.generate.side_effect = [
            json.dumps(plan),
            batch_response(["src/main.ts", "src/service.ts"]),
            batch_response(["src/config.ts", "README.md"]),
        ]

        service = CodeGenerationService(router=router)
        result = service.generate_staged(
            goal="Create a complete web application",
            batch_size=2,
        )

        self.assertTrue(result["validated"])
        self.assertEqual(result["generation_strategy"], "staged")
        self.assertEqual(result["file_count"], 4)
        self.assertEqual(router.generate.call_count, 3)

    def test_generates_python_project_with_python_validation(self):
        plan = make_plan(runtime="python")
        plan["stdin"] = "10\\n+\\n5\\n"
        router = Mock()
        router.generate.side_effect = [
            json.dumps(plan),
            json.dumps({
                "files": [
                    {
                        "path": "main.py",
                        "content": "def main():\n    print('hello')\n\nif __name__ == '__main__':\n    main()\n",
                    }
                ]
            }),
        ]

        service = CodeGenerationService(router=router)
        result = service.generate_staged(
            goal="Create a Python application",
        )

        self.assertTrue(result["validated"])
        self.assertEqual(result["files"][0]["path"], "main.py")
        self.assertEqual(result["stdin"], "10\\n+\\n5\\n")
        self.assertEqual(result["generation_strategy"], "staged")

    def test_retries_invalid_batch(self):
        plan = make_plan()
        router = Mock()
        router.generate.side_effect = [
            json.dumps(plan),
            "invalid response",
            batch_response(["src/main.ts", "src/service.ts"]),
            batch_response(["src/config.ts", "README.md"]),
        ]

        service = CodeGenerationService(router=router)
        result = service.generate_staged(
            goal="Create a complete web application",
            batch_size=2,
        )

        self.assertTrue(result["validated"])
        self.assertEqual(router.generate.call_count, 4)

    def test_splits_invalid_batch_and_preserves_file_order(self):
        plan = make_plan()
        router = Mock()
        router.generate.side_effect = [
            json.dumps(plan),
            "invalid response",
            "also invalid",
            batch_response(["src/main.ts"]),
            batch_response(["src/service.ts"]),
            batch_response(["src/config.ts", "README.md"]),
        ]

        service = CodeGenerationService(router=router)
        result = service.generate_staged(
            goal="Create a complete web application",
            batch_size=2,
        )

        self.assertTrue(result["validated"])
        self.assertEqual(
            [item["path"] for item in result["files"]],
            [
                "src/main.ts",
                "src/service.ts",
                "src/config.ts",
                "README.md",
            ],
        )
        self.assertEqual(router.generate.call_count, 6)

    def test_reports_last_error_when_batch_retries_fail(self):
        plan = make_plan()
        router = Mock()
        router.generate.side_effect = [
            json.dumps(plan),
            "invalid response",
            "also invalid",
        ]

        service = CodeGenerationService(router=router)

        with self.assertRaisesRegex(
            CodeGenerationError,
            "CodeGenerationError: LLM response does not contain valid JSON",
        ):
            service.generate_staged(
                goal="Create a complete web application",
                batch_size=1,
            )

        self.assertEqual(router.generate.call_count, 3)

    def test_rejects_invalid_batch_size_before_planning(self):
        router = Mock()
        service = CodeGenerationService(router=router)

        with self.assertRaises(CodeGenerationError):
            service.generate_staged(
                goal="Create an application",
                batch_size=10,
            )

        router.generate.assert_not_called()



class StdinPlanValidationTests(TestCase):
    def test_accepts_finite_stdin_fixture(self):
        plan = make_plan(runtime="python")
        plan["stdin"] = "10\\n+\\n5\\n"

        result = CodeGenerationService._validate_plan(plan)

        self.assertEqual(result["stdin"], "10\\n+\\n5\\n")

    def test_defaults_missing_stdin_to_empty_string(self):
        plan = make_plan(runtime="python")
        plan.pop("stdin", None)

        result = CodeGenerationService._validate_plan(plan)

        self.assertEqual(result["stdin"], "")

    def test_rejects_non_string_stdin(self):
        plan = make_plan(runtime="python")
        plan["stdin"] = ["10", "+", "5"]

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_rejects_stdin_over_32_kib(self):
        plan = make_plan(runtime="python")
        plan["stdin"] = "x" * 32769

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_rejects_multibyte_stdin_over_32_kib(self):
        plan = make_plan(runtime="python")
        plan["stdin"] = "ش" * 17000

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)



class EntrypointPlanValidationTests(TestCase):
    def test_infers_main_py_when_entrypoint_is_missing(self):
        plan = make_plan(runtime="python")
        plan.pop("entrypoint")

        result = CodeGenerationService._validate_plan(plan)

        self.assertEqual(result["entrypoint"], "main.py")

    def test_recovers_when_declared_entrypoint_is_not_in_manifest(self):
        plan = make_plan(runtime="python")
        plan["entrypoint"] = "calculator.py"

        result = CodeGenerationService._validate_plan(plan)

        self.assertEqual(result["entrypoint"], "main.py")

    def test_infers_src_main_py(self):
        plan = make_plan(runtime="python")
        plan["files"] = [
            {
                "path": "src/main.py",
                "purpose": "Application entry point",
                "depends_on": [],
            }
        ]
        plan["entrypoint"] = ""

        result = CodeGenerationService._validate_plan(plan)

        self.assertEqual(result["entrypoint"], "src/main.py")

    def test_rejects_ambiguous_python_entrypoint(self):
        plan = make_plan(runtime="python")
        plan["entrypoint"] = ""
        plan["files"] = [
            {
                "path": "first.py",
                "purpose": "First module",
                "depends_on": [],
            },
            {
                "path": "second.py",
                "purpose": "Second module",
                "depends_on": [],
            },
        ]

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

