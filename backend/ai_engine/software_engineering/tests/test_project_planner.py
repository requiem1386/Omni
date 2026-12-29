import json
from unittest import TestCase
from unittest.mock import Mock

from ai_engine.software_engineering.code_generator import (
    CodeGenerationError,
    CodeGenerationService,
)


def valid_plan():
    return {
        "summary": "A web application",
        "target": {
            "platform": "web",
            "runtime": "node",
            "language": "TypeScript",
            "framework": "Next.js",
        },
        "architecture": "Modular web application",
        "entrypoint": "src/app/page.tsx",
        "dependencies": ["next", "react"],
        "files": [
            {
                "path": "src/app/page.tsx",
                "purpose": "Main application page",
                "depends_on": ["src/lib/api.ts"],
            },
            {
                "path": "src/lib/api.ts",
                "purpose": "API client",
                "depends_on": [],
            },
        ],
        "test_strategy": "Unit and integration tests",
        "test_command": "npm test",
        "build_strategy": "Production build",
        "build_command": "npm run build",
    }


class ProjectPlanValidationTests(TestCase):
    def test_accepts_non_python_project_manifest(self):
        result = CodeGenerationService._validate_plan(valid_plan())

        self.assertTrue(result["validated"])
        self.assertEqual(result["target"]["runtime"], "node")
        self.assertEqual(result["entrypoint"], "src/app/page.tsx")
        self.assertEqual(len(result["files"]), 2)

    def test_rejects_duplicate_manifest_paths(self):
        plan = valid_plan()
        plan["files"].append({
            "path": "src/lib/API.ts",
            "purpose": "Duplicate",
            "depends_on": [],
        })

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_rejects_unknown_file_dependency(self):
        plan = valid_plan()
        plan["files"][0]["depends_on"] = ["missing.py"]

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_rejects_unsafe_manifest_path(self):
        plan = valid_plan()
        plan["files"][0]["path"] = "../outside.py"

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_rejects_entrypoint_outside_manifest(self):
        plan = valid_plan()
        plan["entrypoint"] = "missing.py"

        with self.assertRaises(CodeGenerationError):
            CodeGenerationService._validate_plan(plan)

    def test_generate_plan_uses_selected_provider(self):
        router = Mock()
        router.generate.return_value = json.dumps(valid_plan())

        service = CodeGenerationService(router=router)
        result = service.generate_plan(
            goal="Create a modern web application",
            provider_name="test-provider",
        )

        self.assertTrue(result["validated"])
        self.assertEqual(
            router.generate.call_args.kwargs["provider_name"],
            "test-provider",
        )

    def test_generate_plan_retries_invalid_response(self):
        router = Mock()
        router.generate.side_effect = [
            "invalid JSON",
            json.dumps(valid_plan()),
        ]

        service = CodeGenerationService(router=router)
        result = service.generate_plan(goal="Create an application")

        self.assertTrue(result["validated"])
        self.assertEqual(router.generate.call_count, 2)

    def test_empty_goal_does_not_call_router(self):
        router = Mock()
        service = CodeGenerationService(router=router)

        with self.assertRaises(CodeGenerationError):
            service.generate_plan(goal=" ")

        router.generate.assert_not_called()
