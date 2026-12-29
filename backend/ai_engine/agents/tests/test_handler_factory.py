
from unittest.mock import Mock

from django.test import SimpleTestCase

from ai_engine.agents.handler_factory import (
    AgentHandlerFactory,
    AgentHandlerFactoryError,
)
from ai_engine.agents.registry import AgentRegistry
from ai_engine.agents.schemas import PlanStep


class AgentHandlerFactoryTests(SimpleTestCase):

    def setUp(self):
        self.router = Mock()
        self.router.generate.return_value = "Specialist result"

        self.factory = AgentHandlerFactory(
            router=self.router,
        )

    def make_step(self, agent_type="coding"):
        return PlanStep(
            step_id="step_1",
            agent_type=agent_type,
            action="analyze",
            description="Analyze the supplied task.",
            depends_on=[],
            input_data={"language": "Python"},
        )

    def test_factory_creates_coding_handler(self):
        handler = self.factory.create_handler("coding")

        result = handler(
            user=None,
            step=self.make_step(),
            context={},
            previous_results={},
        )

        self.assertEqual(result, "Specialist result")
        self.router.generate.assert_called_once()

        kwargs = self.router.generate.call_args.kwargs

        self.assertIn("Coding Agent", kwargs["system_prompt"])
        self.assertIn("Python", kwargs["prompt"])

    def test_factory_creates_research_handler(self):
        handler = self.factory.create_handler("research")

        result = handler(
            user=None,
            step=self.make_step("research"),
            context={},
            previous_results={},
        )

        self.assertEqual(result, "Specialist result")

        kwargs = self.router.generate.call_args.kwargs

        self.assertIn("Research Agent", kwargs["system_prompt"])

    def test_unsupported_agent_is_rejected(self):
        with self.assertRaises(AgentHandlerFactoryError):
            self.factory.create_handler("unknown")

    def test_content_agent_must_use_toolkit(self):
        with self.assertRaises(AgentHandlerFactoryError):
            self.factory.create_handler("content")

    def test_empty_model_response_is_rejected(self):
        self.router.generate.return_value = "   "

        handler = self.factory.create_handler("coding")

        with self.assertRaises(AgentHandlerFactoryError):
            handler(
                user=None,
                step=self.make_step(),
                context={},
                previous_results={},
            )

    def test_registry_receives_specialist_handlers(self):
        registry = AgentRegistry()

        attached = self.factory.attach_to_registry(registry)

        self.assertIn("coding", attached)
        self.assertIn("research", attached)
        self.assertNotIn("content", attached)

        coding_handler = registry.get_handler("coding")

        self.assertTrue(
            getattr(coding_handler, "specialist_handler", False)
        )

    def test_toolkit_managed_content_handler_is_preserved(self):
        registry = AgentRegistry()

        toolkit_handler = Mock()

        registry.register(
            name="Content Agent",
            agent_type="content",
            description="Toolkit content agent.",
            handler=toolkit_handler,
            replace=True,
        )

        self.factory.attach_to_registry(registry)

        self.assertIs(
            registry.get_handler("content"),
            toolkit_handler,
        )

    def test_invalid_router_is_rejected(self):
        with self.assertRaises(AgentHandlerFactoryError):
            AgentHandlerFactory(router=None)
