from django.test import SimpleTestCase

from ai_engine.agents.core import AgentCore
from ai_engine.agents.planner import PlannerError
from ai_engine.agents.registry import AgentRegistry
from ai_engine.agents.schemas import ExecutionPlan, PlanStep
from ai_engine.ml.services.task_segmentation import (
    TaskSegmentationError,
)


class FakePlanner:
    def __init__(self, plan=None):
        self.plan = plan
        self.last_kwargs = None
        self.call_count = 0

    def create_plan(self, **kwargs):
        self.call_count += 1
        self.last_kwargs = kwargs
        return self.plan


class FakeSegmentationService:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.call_count = 0
        self.last_text = None

    def segment(self, text):
        self.call_count += 1
        self.last_text = text
        if self.error:
            raise self.error
        return self.result



class FakeToolkitAdapter:
    def __init__(self, registry):
        self.registry = registry

    def create_handler(self, agent_type):
        return self.registry.get_handler(agent_type)


def make_plan(steps, requires_user_input=False, user_message=""):
    return ExecutionPlan(
        goal="Test goal",
        summary="Test execution plan",
        steps=steps,
        requires_user_input=requires_user_input,
        user_message=user_message,
    )


def make_step(
    step_id="step_1",
    action="general.answer",
    depends_on=None,
    requires_confirmation=False,
):
    return PlanStep(
        step_id=step_id,
        agent_type="general",
        action=action,
        description="Test step",
        depends_on=depends_on or [],
        requires_confirmation=requires_confirmation,
    )


class AgentCoreTests(SimpleTestCase):

    def setUp(self):
        self.registry = AgentRegistry()

    def make_core(self, plan):
        return AgentCore(
            planner=FakePlanner(plan),
            registry=self.registry,
        )

    def make_toolkit_core(self, plan):
        return AgentCore(
            planner=FakePlanner(plan),
            registry=self.registry,
            toolkit_adapter=FakeToolkitAdapter(self.registry),
        )

    def register_general(self, handler):
        self.registry.register(
            name="General",
            agent_type="general",
            description="General agent",
            handler=handler,
            replace=True,
        )

    def test_requires_user_input_stops_execution(self):
        handler_calls = []

        def handler(**kwargs):
            handler_calls.append(kwargs)
            return {"message": "This should never execute."}

        self.register_general(handler)
        plan = make_plan(
            steps=[make_step()],
            requires_user_input=True,
            user_message="Please provide more information.",
        )

        result = self.make_core(plan).run("Test request")

        self.assertEqual(result["status"], "needs_user_input")
        self.assertEqual(result["steps"], [])
        self.assertEqual(result["results"], {})
        self.assertEqual(
            result["message"],
            "Please provide more information.",
        )
        self.assertEqual(handler_calls, [])

    def test_missing_handler_returns_unavailable(self):
        result = self.make_core(
            make_plan([make_step()])
        ).run("Test request")

        self.assertEqual(result["status"], "planned")
        self.assertEqual(result["steps"][0]["status"], "unavailable")

    def test_handler_executes_successfully(self):
        self.register_general(
            lambda **kwargs: {"message": "Task completed"}
        )
        result = self.make_core(
            make_plan([make_step()])
        ).run("Test request")

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["steps"][0]["status"], "completed")
        self.assertEqual(
            result["results"]["step_1"]["message"],
            "Task completed",
        )

    def test_reasoning_confirmation_is_required(self):
        handler_calls = []
        self.register_general(
            lambda **kwargs: handler_calls.append(kwargs) or "Analysis complete"
        )

        plan = make_plan([
            make_step(
                action="general.answer",
                requires_confirmation=True,
            )
        ])
        result = self.make_core(plan).run("Analyze this")

        self.assertEqual(
            result["status"],
            "awaiting_confirmation",
        )
        self.assertEqual(
            result["steps"][0]["status"],
            "awaiting_confirmation",
        )
        self.assertEqual(handler_calls, [])

    def test_confirmed_reasoning_step_executes(self):
        self.register_general(
            lambda **kwargs: "Analysis complete"
        )
        plan = make_plan([
            make_step(
                action="general.answer",
                requires_confirmation=True,
            )
        ])

        result = self.make_core(plan).run(
            "Analyze this",
            confirmed_steps=["step_1"],
        )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(
            result["steps"][0]["result"],
            "Analysis complete",
        )

    def test_unknown_action_is_unavailable_without_execution(self):
        handler_calls = []

        def handler(**kwargs):
            handler_calls.append(kwargs)
            return {"message": "Must not execute"}

        self.register_general(handler)
        plan = make_plan([
            make_step(action="unknown.external_action")
        ])

        result = self.make_core(plan).run("Run unknown action")

        self.assertEqual(
            result["steps"][0]["status"],
            "unavailable",
        )
        self.assertEqual(handler_calls, [])

    def test_tool_action_rejects_non_toolkit_handler(self):
        handler_calls = []

        def handler(**kwargs):
            handler_calls.append(kwargs)
            return {
                "status": "success",
                "tool": "content.generate",
                "output": {"content": "Generated"},
            }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )

        content_step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=False,
        )
        result = self.make_core(
            make_plan([content_step])
        ).run("Generate content")

        self.assertEqual(
            result["steps"][0]["status"],
            "unavailable",
        )
        self.assertEqual(handler_calls, [])

    def test_tool_contract_rejects_plain_text_result(self):
        handler = lambda **kwargs: "Content generated"
        handler.toolkit_managed = True
        handler.toolkit_agent_type = "content"
        handler.toolkit_action_mapping = {
            "content.generate": "content.generate",
            "generate": "content.generate",
        }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )
        step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=False,
        )

        result = self.make_toolkit_core(
            make_plan([step])
        ).run("Generate content")

        self.assertEqual(
            result["steps"][0]["status"],
            "failed",
        )

    def test_tool_contract_accepts_matching_success_result(self):
        handler = lambda **kwargs: {
            "status": "success",
            "tool": "content.generate",
            "output": {"content": "Generated content"},
        }
        handler.toolkit_managed = True
        handler.toolkit_agent_type = "content"
        handler.toolkit_action_mapping = {
            "content.generate": "content.generate",
            "generate": "content.generate",
        }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )
        step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=False,
        )

        result = self.make_toolkit_core(
            make_plan([step])
        ).run("Generate content")

        self.assertEqual(
            result["steps"][0]["status"],
            "completed",
        )

    def test_tool_contract_rejects_mismatched_tool_name(self):
        handler = lambda **kwargs: {
            "status": "success",
            "tool": "some.other.tool",
            "output": {},
        }
        handler.toolkit_managed = True
        handler.toolkit_agent_type = "content"
        handler.toolkit_action_mapping = {
            "content.generate": "content.generate",
            "generate": "content.generate",
        }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )
        step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=False,
        )

        result = self.make_core(
            make_plan([step])
        ).run("Generate content")

        self.assertEqual(
            result["steps"][0]["status"],
            "unavailable",
        )

    def test_confirmed_steps_do_not_bypass_toolkit_confirmation(self):
        calls = []

        def handler(**kwargs):
            calls.append(kwargs)
            return {
                "status": "requires_confirmation",
                "tool": "content.generate",
                "message": "Approval required",
                "confirmation_id": "confirmation-1",
            }

        handler.toolkit_managed = True
        handler.toolkit_agent_type = "content"
        handler.toolkit_action_mapping = {
            "content.generate": "content.generate",
            "generate": "content.generate",
        }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )
        step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=True,
        )

        result = self.make_toolkit_core(
            make_plan([step])
        ).run(
            "Generate content",
            confirmed_steps=["step_1"],
        )

        self.assertEqual(
            result["steps"][0]["status"],
            "awaiting_confirmation",
        )
        self.assertEqual(len(calls), 1)

    def test_toolkit_handler_agent_type_must_match(self):
        calls = []

        def handler(**kwargs):
            calls.append(kwargs)
            return {
                "status": "success",
                "tool": "content.generate",
                "output": {},
            }

        handler.toolkit_managed = True
        handler.toolkit_agent_type = "general"
        handler.toolkit_action_mapping = {
            "content.generate": "content.generate",
        }

        self.registry.register(
            name="Content",
            agent_type="content",
            description="Content agent",
            handler=handler,
            replace=True,
        )
        step = PlanStep(
            step_id="step_1",
            agent_type="content",
            action="content.generate",
            description="Generate content",
            depends_on=[],
            requires_confirmation=False,
        )

        result = self.make_core(
            make_plan([step])
        ).run("Generate content")

        self.assertEqual(
            result["steps"][0]["status"],
            "unavailable",
        )
        self.assertEqual(calls, [])

    def test_unknown_handler_status_is_not_completed(self):
        result = AgentCore._get_handler_status({
            "status": "processing",
            "message": "Still processing",
        })
        self.assertEqual(result, "failed")

    def test_known_handler_statuses_are_mapped(self):
        cases = {
            "success": "completed",
            "completed": "completed",
            "requires_confirmation": "awaiting_confirmation",
            "awaiting_confirmation": "awaiting_confirmation",
            "denied": "denied",
            "failed": "failed",
            "unsupported_action": "unavailable",
        }
        for handler_status, expected in cases.items():
            with self.subTest(handler_status=handler_status):
                self.assertEqual(
                    AgentCore._get_handler_status({
                        "status": handler_status,
                    }),
                    expected,
                )

    def test_legacy_handler_results_without_status_remain_completed(self):
        self.assertEqual(
            AgentCore._get_handler_status({
                "message": "Task completed",
            }),
            "completed",
        )
        self.assertEqual(
            AgentCore._get_handler_status("Task completed"),
            "completed",
        )

    def test_handler_status_matching_is_case_insensitive(self):
        self.assertEqual(
            AgentCore._get_handler_status({
                "status": "SUCCESS",
            }),
            "completed",
        )


class AgentCoreSegmentationIntegrationTests(SimpleTestCase):

    def setUp(self):
        self.registry = AgentRegistry()
        self.task_segments = [
            {
                "id": "step_1",
                "order": 1,
                "text": "Research the topic",
                "intent": "research",
                "intent_confidence": 0.95,
                "is_ambiguous": False,
                "requires_clarification": False,
                "depends_on": [],
                "connector_to_next": "and then",
            },
            {
                "id": "step_2",
                "order": 2,
                "text": "Summarize the findings",
                "intent": "research",
                "intent_confidence": 0.90,
                "is_ambiguous": False,
                "requires_clarification": False,
                "depends_on": ["step_1"],
                "connector_to_next": None,
            },
        ]

    def test_segmentation_steps_are_passed_to_planner(self):
        plan = make_plan([make_step()])
        planner = FakePlanner(plan)
        segmentation = FakeSegmentationService(
            result={
                "success": True,
                "segmented": True,
                "task_count": 2,
                "steps": self.task_segments,
            }
        )
        core = AgentCore(
            planner=planner,
            registry=self.registry,
            segmentation_service=segmentation,
        )

        result = core._load_plan(
            user_request="Research the topic and then summarize it",
            context={},
            provider_name=None,
            execution_plan=None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(segmentation.call_count, 1)
        self.assertEqual(
            segmentation.last_text,
            "Research the topic and then summarize it",
        )
        self.assertEqual(planner.call_count, 1)
        self.assertEqual(
            planner.last_kwargs["task_segments"],
            self.task_segments,
        )

    def test_ambiguity_flags_are_preserved_for_planner(self):
        ambiguous_segments = [
            {
                "id": "step_1",
                "order": 1,
                "text": "Research the topic",
                "intent": "research",
                "intent_confidence": 0.41,
                "is_ambiguous": True,
                "requires_clarification": True,
                "depends_on": [],
                "connector_to_next": "and then",
            },
            {
                "id": "step_2",
                "order": 2,
                "text": "Write a report",
                "intent": "content",
                "intent_confidence": 0.82,
                "is_ambiguous": False,
                "requires_clarification": False,
                "depends_on": ["step_1"],
                "connector_to_next": None,
            },
        ]
        planner = FakePlanner(make_plan([make_step()]))
        segmentation = FakeSegmentationService(
            result={
                "success": True,
                "segmented": True,
                "task_count": 2,
                "steps": ambiguous_segments,
            }
        )
        core = AgentCore(
            planner=planner,
            registry=self.registry,
            segmentation_service=segmentation,
        )

        core._load_plan(
            user_request="Research the topic and then write a report",
            context={},
            provider_name=None,
            execution_plan=None,
        )
        passed_segments = planner.last_kwargs["task_segments"]

        self.assertEqual(len(passed_segments), 2)
        self.assertTrue(passed_segments[0]["is_ambiguous"])
        self.assertTrue(
            passed_segments[0]["requires_clarification"]
        )
        self.assertFalse(passed_segments[1]["is_ambiguous"])
        self.assertFalse(
            passed_segments[1]["requires_clarification"]
        )

    def test_segmentation_failure_uses_standard_planner_path(self):
        plan = make_plan([make_step()])
        planner = FakePlanner(plan)
        segmentation = FakeSegmentationService(
            error=TaskSegmentationError(
                "Simulated segmentation failure"
            )
        )
        core = AgentCore(
            planner=planner,
            registry=self.registry,
            segmentation_service=segmentation,
        )

        result = core._load_plan(
            user_request="Write a Python program",
            context={},
            provider_name=None,
            execution_plan=None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(segmentation.call_count, 1)
        self.assertEqual(planner.call_count, 1)
        self.assertNotIn(
            "task_segments",
            planner.last_kwargs,
        )

    def test_saved_execution_plan_bypasses_segmentation_and_planner(self):
        saved_plan = make_plan([
            make_step(step_id="step_1"),
            make_step(
                step_id="step_2",
                depends_on=["step_1"],
            ),
        ])
        planner = FakePlanner()
        segmentation = FakeSegmentationService(
            error=RuntimeError("Segmentation must not run")
        )
        core = AgentCore(
            planner=planner,
            registry=self.registry,
            segmentation_service=segmentation,
        )

        restored_plan = core._load_plan(
            user_request="Continue previous workflow",
            context={},
            provider_name=None,
            execution_plan=saved_plan,
        )

        self.assertIsInstance(restored_plan, ExecutionPlan)
        self.assertEqual(len(restored_plan.steps), 2)
        self.assertEqual(
            restored_plan.steps[1].depends_on,
            ["step_1"],
        )
        self.assertIsNot(restored_plan, saved_plan)
        self.assertEqual(segmentation.call_count, 0)
        self.assertEqual(planner.call_count, 0)

    def test_saved_plan_dict_bypasses_segmentation(self):
        saved_plan = make_plan([make_step()])
        planner = FakePlanner()
        segmentation = FakeSegmentationService()
        core = AgentCore(
            planner=planner,
            registry=self.registry,
            segmentation_service=segmentation,
        )

        restored_plan = core._load_plan(
            user_request="Continue previous workflow",
            context={},
            provider_name=None,
            execution_plan=saved_plan.to_dict(),
        )

        self.assertIsInstance(restored_plan, ExecutionPlan)
        self.assertEqual(len(restored_plan.steps), 1)
        self.assertEqual(segmentation.call_count, 0)
        self.assertEqual(planner.call_count, 0)
