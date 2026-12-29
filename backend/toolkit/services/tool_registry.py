
import logging
from dataclasses import dataclass
from typing import Callable

from django.db import transaction

from toolkit.models import Tool

logger = logging.getLogger(__name__)


class ToolRegistryError(Exception):
    pass


class ToolNotFound(ToolRegistryError):
    pass


class ToolAlreadyRegistered(ToolRegistryError):
    pass


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    display_name: str
    description: str
    category: str
    risk_level: str = Tool.RiskLevel.LOW
    requires_confirmation: bool = False
    handler: Callable | None = None


class ToolRegistry:

    def __init__(self):
        self._handlers = {}

    def register(self, definition: ToolDefinition):
        if not isinstance(definition, ToolDefinition):
            raise ToolRegistryError("Invalid tool definition.")

        required_fields = {
            "name": definition.name,
            "display_name": definition.display_name,
            "description": definition.description,
            "category": definition.category,
        }

        for field_name, value in required_fields.items():
            if not isinstance(value, str) or not value.strip():
                raise ToolRegistryError(
                    f"{field_name} is required."
                )

        if not isinstance(definition.requires_confirmation, bool):
            raise ToolRegistryError(
                "requires_confirmation must be a boolean."
            )

        valid_risks = {
            choice[0] for choice in Tool.RiskLevel.choices
        }

        if definition.risk_level not in valid_risks:
            raise ToolRegistryError("Invalid risk level.")

        if definition.name in self._handlers:
            raise ToolAlreadyRegistered(
                f"Tool '{definition.name}' is already registered."
            )

        with transaction.atomic():
            tool, created = Tool.objects.get_or_create(
                name=definition.name,
                defaults={
                    "display_name": definition.display_name,
                    "description": definition.description,
                    "category": definition.category,
                    "risk_level": definition.risk_level,
                    "requires_confirmation": definition.requires_confirmation,
                },
            )

            if not created:
                raise ToolAlreadyRegistered(
                    f"Tool '{definition.name}' already exists."
                )

        self._handlers[definition.name] = definition.handler

        logger.info(
            "Tool registered. Name=%s Category=%s",
            definition.name,
            definition.category,
        )

        return tool

    def register_existing(self, definition: ToolDefinition):
        """
        Attach a runtime handler to an existing database tool.
        Does not create or modify database records.
        """
        if not isinstance(definition, ToolDefinition):
            raise ToolRegistryError("Invalid tool definition.")

        if not definition.name or not definition.name.strip():
            raise ToolRegistryError("Tool name is required.")

        if definition.name in self._handlers:
            raise ToolAlreadyRegistered(
                f"Tool '{definition.name}' already has a runtime handler."
            )

        try:
            tool = Tool.objects.get(name=definition.name)
        except Tool.DoesNotExist as exc:
            raise ToolNotFound(
                f"Tool '{definition.name}' not found."
            ) from exc

        self._handlers[definition.name] = definition.handler

        logger.info(
            "Existing tool handler attached. Name=%s",
            definition.name,
        )

        return tool

    def replace_handler(self, definition: ToolDefinition):
        """
        Replace the runtime handler for an existing database tool.
        Does not create or modify database records.
        """
        if not isinstance(definition, ToolDefinition):
            raise ToolRegistryError("Invalid tool definition.")

        if not definition.name or not definition.name.strip():
            raise ToolRegistryError("Tool name is required.")

        if not callable(definition.handler):
            raise ToolRegistryError("Tool handler must be callable.")

        try:
            tool = Tool.objects.get(name=definition.name)
        except Tool.DoesNotExist as exc:
            raise ToolNotFound(
                f"Tool '{definition.name}' not found."
            ) from exc

        self._handlers[definition.name] = definition.handler

        logger.info(
            "Runtime handler replaced. Name=%s",
            definition.name,
        )

        return tool

    def get(self, name: str):
        try:
            return Tool.objects.get(name=name)
        except Tool.DoesNotExist as exc:
            raise ToolNotFound(
                f"Tool '{name}' not found."
            ) from exc

    def get_handler(self, name: str):
        if name not in self._handlers:
            raise ToolNotFound(
                f"No runtime handler registered for '{name}'."
            )

        handler = self._handlers[name]

        if handler is None:
            raise ToolNotFound(
                f"Tool '{name}' has no executable handler."
            )

        return handler

    def list_tools(self, enabled_only=True):
        queryset = Tool.objects.all()

        if enabled_only:
            queryset = queryset.filter(is_enabled=True)

        return queryset

    def unregister(self, name: str, delete_from_database=False):
        if name not in self._handlers:
            raise ToolNotFound(
                f"Tool '{name}' not registered."
            )

        self._handlers.pop(name)

        if delete_from_database:
            Tool.objects.filter(name=name).delete()

        logger.info("Runtime handler unregistered. Name=%s", name)

        return True

    def clear_runtime_handlers(self):
        self._handlers.clear()
