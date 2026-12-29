from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from projects.services.filesystem_service import WorkspaceFileSystem

from ai_engine.software_engineering.context import ProjectContextBuilder
from ai_engine.software_engineering.engine import SoftwareEngineeringEngine
from ai_engine.software_engineering.planner import SoftwareEngineeringPlanner
from ai_engine.software_engineering.schemas import (
    EngineeringMode,
    EngineeringPlan,
    EngineeringRequest,
    EngineeringRisk,
    EngineeringTask,
    EngineeringTaskStatus,
    EngineeringTaskType,
    ProjectContext,
)


class EngineeringSchemaTests(TestCase):

    def make_task(self, task_id, dependencies=None):
        return EngineeringTask(
            task_id=task_id,
            title=f"Task {task_id}",
            description=f"Description {task_id}",
            task_type=EngineeringTaskType.ANALYSIS,
            dependencies=dependencies or [],
        )

    def make_plan(self, tasks):
        return EngineeringPlan(
            request_id="request-1",
            project_id="project-1",
            summary="Test plan",
            tasks=tasks,
        )

    def test_valid_dependency_graph(self):
        plan = self.make_plan([
            self.make_task("a"),
            self.make_task("b", ["a"]),
            self.make_task("c", ["b"]),
        ])
        plan.validate()

    def test_dependency_cycle_is_rejected(self):
        plan = self.make_plan([
            self.make_task("a", ["b"]),
            self.make_task("b", ["a"]),
        ])
        with self.assertRaises(ValueError):
            plan.validate()

    def test_unknown_dependency_is_rejected(self):
        plan = self.make_plan([
            self.make_task("a", ["missing"]),
        ])
        with self.assertRaises(ValueError):
            plan.validate()

    def test_duplicate_task_ids_are_rejected(self):
        plan = self.make_plan([
            self.make_task("same"),
            self.make_task("same"),
        ])
        with self.assertRaises(ValueError):
            plan.validate()

    def test_empty_goal_is_rejected(self):
        request = EngineeringRequest(
            goal=" ",
            project_id="project-1",
        )
        with self.assertRaises(ValueError):
            request.validate()


class ProjectContextBuilderTests(TestCase):

    def test_discovers_project_files_and_excludes_secrets(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)

            (root / "README.md").write_text(
                "# Example project",
                encoding="utf-8",
            )
            (root / "manage.py").write_text(
                "print('hello')",
                encoding="utf-8",
            )
            (root / ".env").write_text(
                "SECRET=value",
                encoding="utf-8",
            )

            ignored = root / "node_modules"
            ignored.mkdir()
            (ignored / "package.json").write_text(
                "{}",
                encoding="utf-8",
            )

            project = SimpleNamespace(
                id="project-1",
                name="Example",
                description="Test project",
            )

            builder = ProjectContextBuilder()

            with patch.object(
                WorkspaceFileSystem,
                "project_root",
                return_value=str(root),
            ):
                context = builder.build(
                    project,
                    include_file_contents=True,
                )

            self.assertIn("README.md", context.project_structure)
            self.assertIn("manage.py", context.project_structure)
            self.assertNotIn(".env", context.project_structure)
            self.assertFalse(
                any(path.startswith("node_modules/") for path in context.project_structure)
            )
            self.assertEqual(context.detected_languages, ["Python"])
            self.assertIn("Django", context.detected_frameworks)
            self.assertNotIn(".env", context.relevant_files)


class SoftwareEngineeringPlannerTests(TestCase):

    def test_converts_generic_plan_without_execution(self):
        generic_step = SimpleNamespace(
            step_id="step-1",
            action="code_review",
            description="Review the existing code.",
            depends_on=[],
            agent_type="coding",
            requires_confirmation=False,
        )

        generic_planner = Mock()
        generic_planner.create_plan.return_value = SimpleNamespace(
            summary="Review project code.",
            steps=[generic_step],
            requires_user_input=False,
            user_message="",
            version=1,
        )

        planner = SoftwareEngineeringPlanner(planner=generic_planner)

        request = EngineeringRequest(
            goal="Review this project.",
            project_id="project-1",
        )

        plan = planner.create_plan(request)

        self.assertEqual(len(plan.tasks), 1)
        self.assertEqual(
            plan.tasks[0].task_type,
            EngineeringTaskType.CODE_REVIEW,
        )
        self.assertEqual(plan.tasks[0].assigned_agent, "coding")
        self.assertTrue(plan.metadata["planning_only"])
        generic_planner.create_plan.assert_called_once()


class SoftwareEngineeringEngineTests(TestCase):

    def test_plan_returns_ready_result_without_execution(self):
        project = SimpleNamespace(
            id="project-1",
            name="Example",
            description="Example project",
        )

        context = ProjectContext(
            project_id="project-1",
            project_name="Example",
            project_root="",
            project_structure=["README.md"],
        )

        context_builder = Mock()
        context_builder.build.return_value = context

        plan = EngineeringPlan(
            request_id="request-1",
            project_id="project-1",
            summary="Create a project plan.",
            tasks=[],
        )

        planner = Mock()
        planner.create_plan.return_value = plan

        engine = SoftwareEngineeringEngine(
            context_builder=context_builder,
            planner=planner,
        )

        result = engine.plan(
            project=project,
            goal="Analyze this project.",
            mode=EngineeringMode.GUIDED,
        )

        self.assertEqual(result.status, EngineeringTaskStatus.READY)
        self.assertIsNotNone(result.plan)
        self.assertTrue(result.metadata["planning_only"])
        self.assertFalse(result.metadata["execution_enabled"])
        context_builder.build.assert_called_once()
        planner.create_plan.assert_called_once()

    def test_invalid_request_returns_failed_result(self):
        project = SimpleNamespace(
            id="project-1",
            name="Example",
            description="",
        )

        context_builder = Mock()
        planner = Mock()

        engine = SoftwareEngineeringEngine(
            context_builder=context_builder,
            planner=planner,
        )

        result = engine.plan(
            project=project,
            goal="",
        )

        self.assertEqual(result.status, EngineeringTaskStatus.FAILED)
        self.assertTrue(result.errors)
        context_builder.build.assert_not_called()
        planner.create_plan.assert_not_called()
