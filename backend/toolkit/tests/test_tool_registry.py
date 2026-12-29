
from django.test import TestCase

from toolkit.models import Tool
from toolkit.services.tool_registry import (
    ToolDefinition,
    ToolRegistry,
    ToolRegistryError,
    ToolAlreadyRegistered,
    ToolNotFound,
)


class ToolRegistryTests(TestCase):

    def setUp(self):
        self.registry = ToolRegistry()

    def make_definition(self, name="test.echo", handler=None):
        return ToolDefinition(
            name=name,
            display_name="Test Echo",
            description="A test tool.",
            category="testing",
            risk_level=Tool.RiskLevel.LOW,
            requires_confirmation=False,
            handler=handler,
        )

    def test_register_creates_database_tool(self):
        tool = self.registry.register(self.make_definition())

        self.assertEqual(tool.name, "test.echo")
        self.assertTrue(
            Tool.objects.filter(name="test.echo").exists()
        )

    def test_register_stores_runtime_handler(self):
        def handler(user, input_data):
            return {"result": input_data["value"]}

        self.registry.register(
            self.make_definition(handler=handler)
        )

        self.assertIs(
            self.registry.get_handler("test.echo"),
            handler,
        )

    def test_register_rejects_duplicate_runtime_name(self):
        self.registry.register(self.make_definition())

        with self.assertRaises(ToolAlreadyRegistered):
            self.registry.register(self.make_definition())

    def test_register_rejects_existing_database_tool(self):
        Tool.objects.create(
            name="test.echo",
            display_name="Existing Tool",
            description="Already exists.",
            category="testing",
        )

        with self.assertRaises(ToolAlreadyRegistered):
            self.registry.register(self.make_definition())

    def test_register_rejects_invalid_definition(self):
        with self.assertRaises(ToolRegistryError):
            self.registry.register(None)

    def test_get_returns_database_tool(self):
        registered = self.registry.register(
            self.make_definition()
        )

        retrieved = self.registry.get("test.echo")

        self.assertEqual(retrieved.pk, registered.pk)

    def test_get_missing_tool_raises_not_found(self):
        with self.assertRaises(ToolNotFound):
            self.registry.get("missing.tool")

    def test_get_handler_missing_handler_raises_not_found(self):
        self.registry.register(self.make_definition())

        with self.assertRaises(ToolNotFound):
            self.registry.get_handler("test.echo")

    def test_unregister_removes_only_runtime_handler(self):
        def handler(user, input_data):
            return {"ok": True}

        self.registry.register(
            self.make_definition(handler=handler)
        )

        self.registry.unregister("test.echo")

        self.assertTrue(
            Tool.objects.filter(name="test.echo").exists()
        )

        with self.assertRaises(ToolNotFound):
            self.registry.get_handler("test.echo")

    def test_clear_runtime_handlers_keeps_database_tools(self):
        self.registry.register(self.make_definition())

        self.registry.clear_runtime_handlers()

        self.assertTrue(
            Tool.objects.filter(name="test.echo").exists()
        )
