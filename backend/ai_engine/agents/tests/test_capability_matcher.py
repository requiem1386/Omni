
from django.test import SimpleTestCase

from ai_engine.agents.capability_matcher import (
    CapabilityMatcher,
    CapabilityMatchingError,
)
from ai_engine.agents.registry import AgentRegistry


class CapabilityMatcherTests(SimpleTestCase):

    def setUp(self):
        self.registry = AgentRegistry()

        for definition in self.registry.list_agents(
            enabled_only=False
        ):
            agent_type = definition["agent_type"]

            def handler(**kwargs):
                return "Task completed"

            self.registry.register(
                name=definition["name"],
                agent_type=agent_type,
                description=definition["description"],
                handler=handler,
                capabilities=definition["capabilities"],
                replace=True,
            )

        self.matcher = CapabilityMatcher(self.registry)

    def test_python_task_selects_coding_agent(self):
        result = self.matcher.match(
            "Write Python code and fix a bug."
        )

        self.assertEqual(
            result["selection_status"],
            "matched",
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "coding",
        )

    def test_machine_learning_task_selects_data_agent(self):
        result = self.matcher.match(
            "Build a machine learning model."
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "data_analysis",
        )

    def test_persian_coding_task_selects_coding_agent(self):
        result = self.matcher.match(
            "یک برنامه پایتون بنویس و باگ آن را رفع کن."
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "coding",
        )

    def test_research_task_selects_research_agent(self):
        result = self.matcher.match(
            "Research this topic and evaluate sources."
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "research",
        )

    
    def test_disabled_agent_is_not_selected(self):
        self.registry.set_enabled("coding", False)

        result = self.matcher.match(
            "Write Python code."
        )

        self.assertEqual(
            result["selection_status"],
            "no_suitable_agent",
        )

        self.assertIsNone(result["selected"])

    def test_agent_without_handler_is_excluded(self):
        registry = AgentRegistry()
        matcher = CapabilityMatcher(registry)

        result = matcher.match(
            "Write Python code."
        )

        self.assertEqual(
            result["selection_status"],
            "no_suitable_agent",
        )

    def test_include_unavailable_returns_suggestions(self):
        registry = AgentRegistry()
        matcher = CapabilityMatcher(registry)

        result = matcher.match(
            "Write Python code.",
            include_unavailable=True,
        )

        self.assertEqual(
            result["selection_status"],
            "matched",
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "coding",
        )

        self.assertFalse(
            result["selected"]["available"]
        )

    def test_explicit_capability_matching(self):
        result = self.matcher.match(
            "Complete this technical task.",
            required_capabilities=["debugging"],
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "coding",
        )

    def test_rank_returns_ordered_candidates(self):
        result = self.matcher.rank(
            "Write Python code.",
        )

        scores = [
            item["score"]
            for item in result["matches"]
        ]

        self.assertEqual(
            scores,
            sorted(scores, reverse=True),
        )

    def test_unknown_capability_is_rejected(self):
        with self.assertRaises(CapabilityMatchingError):
            self.matcher.match(
                "Test task",
                required_capabilities=["unknown_skill"],
            )

    def test_non_string_task_is_rejected(self):
        with self.assertRaises(CapabilityMatchingError):
            self.matcher.match(None)

    def test_empty_task_uses_general_capability(self):
        result = self.matcher.match(
            "Please help me."
        )

        self.assertEqual(
            result["required_capabilities"],
            ["general_assistance"],
        )

        self.assertEqual(
            result["selected"]["agent_type"],
            "general",
        )

    def test_confirmation_setting_is_preserved(self):
        self.registry.register(
            name="Coding",
            agent_type="coding",
            description="Coding agent",
            handler=lambda **kwargs: "Done",
            requires_confirmation=True,
            replace=True,
        )

        result = self.matcher.match(
            "Write Python code."
        )

        self.assertTrue(
            result["selected"]["requires_confirmation"]
        )
