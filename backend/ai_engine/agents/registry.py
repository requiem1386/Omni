
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .schemas import SUPPORTED_AGENT_TYPES


class AgentRegistryError(Exception):
    """Raised when an agent registration or lookup fails."""


DEFAULT_AGENT_CAPABILITIES = {
    "general": [
        "general_assistance",
        "reasoning",
        "explanation",
        "planning",
        "question_answering",
    ],
    "research": [
        "research",
        "information_synthesis",
        "comparison",
        "source_evaluation",
        "report_writing",
    ],
    "coding": [
        "code_generation",
        "code_review",
        "debugging",
        "testing",
        "software_architecture",
        "programming_explanation",
    ],
    "content": [
        "content_generation",
        "writing",
        "editing",
        "creative_writing",
        "summarization",
    ],
    "creative_studio": [
        "content_generation",
        "writing",
        "editing",
        "creative_writing",
        "summarization",
        "translation",
        "web_research",
        "source_evaluation",
        "information_synthesis",
        "report_writing",
        "image_generation",
        "image_editing",
        "video_generation",
        "document_generation",
        "document_extraction",
        "ocr",
    ],
    "social_media": [
        "social_media_strategy",
        "campaign_planning",
        "social_content",
        "engagement_analysis",
        "content_calendar",
    ],
    "data_analysis": [
        "data_analysis",
        "statistics",
        "data_visualization",
        "machine_learning",
        "data_interpretation",
    ],
    "file_management": [
        "file_organization",
        "file_processing",
        "file_analysis",
        "file_naming",
    ],
    "automation": [
        "workflow_design",
        "task_automation",
        "scheduling",
        "orchestration",
        "process_optimization",
    ],
    "browser": [
        "web_research",
        "web_navigation",
        "webpage_analysis",
        "online_information_retrieval",
    ],
    "communication": [
        "email_drafting",
        "message_writing",
        "communication_planning",
        "conversation_summarization",
    ],
}


@dataclass(slots=True)
class AgentDefinition:
    name: str
    agent_type: str
    description: str
    handler: Callable[..., Any] | None = None
    enabled: bool = True
    requires_confirmation: bool = False
    capabilities: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "agent_type": self.agent_type,
            "description": self.description,
            "enabled": self.enabled,
            "requires_confirmation": self.requires_confirmation,
            "available": self.handler is not None,
            "capabilities": list(self.capabilities),
        }


class AgentRegistry:

    MAX_CAPABILITIES_PER_AGENT = 50
    MAX_CAPABILITY_LENGTH = 80

    def __init__(self):
        self._agents: dict[str, AgentDefinition] = {}
        self._register_default_agents()

    @classmethod
    def _normalize_capabilities(
        cls,
        capabilities: Iterable[str] | None,
        agent_type: str,
    ) -> list[str]:

        if capabilities is None:
            capabilities = DEFAULT_AGENT_CAPABILITIES.get(
                agent_type,
                [],
            )

        if isinstance(capabilities, (str, bytes)):
            raise AgentRegistryError(
                "Capabilities must be an iterable of strings, not a string."
            )

        try:
            items = list(capabilities)
        except TypeError as exc:
            raise AgentRegistryError(
                "Capabilities must be an iterable of strings."
            ) from exc

        if len(items) > cls.MAX_CAPABILITIES_PER_AGENT:
            raise AgentRegistryError(
                "An agent cannot have more than 50 capabilities."
            )

        normalized = []
        seen = set()

        for capability in items:
            if not isinstance(capability, str):
                raise AgentRegistryError(
                    "Every capability must be a string."
                )

            capability = capability.strip().lower()

            if not capability:
                raise AgentRegistryError(
                    "Capabilities cannot contain empty values."
                )

            if len(capability) > cls.MAX_CAPABILITY_LENGTH:
                raise AgentRegistryError(
                    "Capability names cannot exceed 80 characters."
                )

            if capability not in seen:
                normalized.append(capability)
                seen.add(capability)

        return normalized

    def register(
        self,
        name: str,
        agent_type: str,
        description: str,
        handler: Callable[..., Any] | None = None,
        enabled: bool = True,
        requires_confirmation: bool = False,
        replace: bool = False,
        capabilities: Iterable[str] | None = None,
    ) -> AgentDefinition:

        if not isinstance(name, str):
            raise AgentRegistryError(
                "Agent name must be a string."
            )

        if not isinstance(description, str):
            raise AgentRegistryError(
                "Agent description must be a string."
            )

        name = name.strip()
        description = description.strip()

        if not name:
            raise AgentRegistryError(
                "Agent name cannot be empty."
            )

        if not description:
            raise AgentRegistryError(
                "Agent description cannot be empty."
            )

        if not isinstance(agent_type, str):
            raise AgentRegistryError(
                "agent_type must be a string."
            )

        agent_type = agent_type.strip().lower()

        if agent_type not in SUPPORTED_AGENT_TYPES:
            raise AgentRegistryError(
                f"Unsupported agent type: {agent_type}"
            )

        if not isinstance(enabled, bool):
            raise AgentRegistryError(
                "enabled must be a boolean."
            )

        if not isinstance(requires_confirmation, bool):
            raise AgentRegistryError(
                "requires_confirmation must be a boolean."
            )

        if not isinstance(replace, bool):
            raise AgentRegistryError(
                "replace must be a boolean."
            )

        if handler is not None and not callable(handler):
            raise AgentRegistryError(
                "Agent handler must be callable."
            )

        normalized_capabilities = self._normalize_capabilities(
            capabilities,
            agent_type,
        )

        if agent_type in self._agents and not replace:
            raise AgentRegistryError(
                f"Agent already registered: {agent_type}"
            )

        definition = AgentDefinition(
            name=name,
            agent_type=agent_type,
            description=description,
            handler=handler,
            enabled=enabled,
            requires_confirmation=requires_confirmation,
            capabilities=normalized_capabilities,
        )

        self._agents[agent_type] = definition

        return definition

    def get(self, agent_type: str) -> AgentDefinition:

        definition = self._agents.get(agent_type)

        if definition is None:
            raise AgentRegistryError(
                f"Agent not found: {agent_type}"
            )

        if not definition.enabled:
            raise AgentRegistryError(
                f"Agent is disabled: {agent_type}"
            )

        return definition

    def get_handler(
        self,
        agent_type: str,
    ) -> Callable[..., Any]:

        definition = self.get(agent_type)

        if definition.handler is None:
            raise AgentRegistryError(
                f"Agent has no execution handler: {agent_type}"
            )

        return definition.handler

    def unregister(self, agent_type: str) -> None:

        if agent_type not in self._agents:
            raise AgentRegistryError(
                f"Agent not found: {agent_type}"
            )

        del self._agents[agent_type]

    def list_agents(
        self,
        enabled_only: bool = True,
    ) -> list[dict[str, Any]]:

        definitions = self._agents.values()

        if enabled_only:
            definitions = [
                agent
                for agent in definitions
                if agent.enabled
            ]

        return [
            agent.to_dict()
            for agent in definitions
        ]

    def set_enabled(
        self,
        agent_type: str,
        enabled: bool,
    ) -> AgentDefinition:

        if not isinstance(enabled, bool):
            raise AgentRegistryError(
                "enabled must be a boolean."
            )

        definition = self._agents.get(agent_type)

        if definition is None:
            raise AgentRegistryError(
                f"Agent not found: {agent_type}"
            )

        definition.enabled = enabled

        return definition

    def _register_default_agents(self) -> None:

        defaults = [
            (
                "General Agent",
                "general",
                "Handles general questions and everyday assistance.",
            ),
            (
                "Research Agent",
                "research",
                "Researches topics and gathers information.",
            ),
            (
                "Coding Agent",
                "coding",
                "Writes, reviews, tests, and debugs code.",
            ),
            (
                "Content Agent",
                "content",
                "Creates written and creative content.",
            ),
            (
                "Creative Studio",
                "creative_studio",
                "Creates content, researches the web, and coordinates creative media tasks.",
            ),
            (
                "Social Media Agent",
                "social_media",
                "Plans and manages social media workflows.",
            ),
            (
                "Data Analysis Agent",
                "data_analysis",
                "Analyzes datasets and produces insights.",
            ),
            (
                "File Management Agent",
                "file_management",
                "Organizes and processes user files.",
            ),
            (
                "Automation Agent",
                "automation",
                "Coordinates automated workflows.",
            ),
            (
                "Browser Agent",
                "browser",
                "Performs authorized browser-based tasks.",
            ),
            (
                "Communication Agent",
                "communication",
                "Handles authorized communication workflows.",
            ),
        ]

        for name, agent_type, description in defaults:
            self.register(
                name=name,
                agent_type=agent_type,
                description=description,
                handler=None,
            )
