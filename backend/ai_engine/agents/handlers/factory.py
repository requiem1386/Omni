
from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES

from .base import BaseAgentHandler
from .prompts import AGENT_SYSTEM_PROMPTS


class AgentHandlerFactory:
    """
    Creates and registers specialist LLM handlers for OMNI AI.

    Existing executable handlers are preserved by default.
    """

    def __init__(
        self,
        router,
        memory_context=None,
        provider_name=None,
    ):
        if not callable(getattr(router, "generate", None)):
            raise ValueError("A valid LLM router is required.")

        self.router = router
        self.memory_context = memory_context
        self.provider_name = provider_name

    def create_handler(self, agent_type):
        """Create a handler for one supported agent type."""

        if not isinstance(agent_type, str):
            raise ValueError("agent_type must be a string.")

        agent_type = agent_type.strip().lower()

        if agent_type not in SUPPORTED_AGENT_TYPES:
            raise ValueError(
                f"Unsupported agent type: {agent_type}"
            )

        system_prompt = AGENT_SYSTEM_PROMPTS.get(agent_type)

        if not system_prompt:
            raise ValueError(
                f"No system prompt configured for: {agent_type}"
            )

        return BaseAgentHandler(
            router=self.router,
            agent_type=agent_type,
            system_prompt=system_prompt,
            memory_context=self.memory_context,
            provider_name=self.provider_name,
        )

    def create_all_handlers(self, exclude=None):
        """
        Build handlers for all supported agent types.

        Content is excluded by default because its execution
        is managed by AgentToolkitAdapter.

        Passing exclude=[] includes every supported agent.
        """

        if exclude is None:
            excluded = {"content"}
        else:
            excluded = set(exclude)

        unknown_exclusions = excluded - set(SUPPORTED_AGENT_TYPES)

        if unknown_exclusions:
            raise ValueError(
                "Unknown excluded agent types: "
                + ", ".join(sorted(unknown_exclusions))
            )

        handlers = {}

        for agent_type in sorted(SUPPORTED_AGENT_TYPES):
            if agent_type in excluded:
                continue

            handlers[agent_type] = self.create_handler(agent_type)

        return handlers

    def register_handlers(
        self,
        registry,
        exclude=None,
        preserve_existing=True,
    ):
        """
        Register specialist handlers in an AgentRegistry.

        Existing handlers are preserved when preserve_existing=True.
        Existing enabled/disabled state and confirmation settings
        are retained when a handler without an implementation
        is replaced.

        Returns a list of agent types that received new handlers.
        """

        if not callable(getattr(registry, "register", None)):
            raise ValueError("A valid agent registry is required.")

        if not callable(getattr(registry, "list_agents", None)):
            raise ValueError(
                "Registry must provide list_agents()."
            )

        if not isinstance(preserve_existing, bool):
            raise ValueError(
                "preserve_existing must be a boolean."
            )

        handlers = self.create_all_handlers(exclude=exclude)

        existing_agents = registry.list_agents(
            enabled_only=False
        )

        existing_by_type = {
            item["agent_type"]: item
            for item in existing_agents
        }

        registered = []

        for agent_type, handler in handlers.items():
            existing = existing_by_type.get(agent_type)

            if (
                preserve_existing
                and existing is not None
                and existing.get("available", False)
            ):
                continue

            if existing is None:
                name = agent_type.replace("_", " ").title()
                description = (
                    f"Specialist {agent_type.replace('_', ' ')} agent."
                )
                enabled = True
                requires_confirmation = False
            else:
                name = existing["name"]
                description = existing["description"]
                enabled = existing["enabled"]
                requires_confirmation = existing[
                    "requires_confirmation"
                ]

            registry.register(
                name=name,
                agent_type=agent_type,
                description=description,
                handler=handler,
                enabled=enabled,
                requires_confirmation=requires_confirmation,
                replace=existing is not None,
            )

            registered.append(agent_type)

        return registered
