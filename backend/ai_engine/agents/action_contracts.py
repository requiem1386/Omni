
from dataclasses import dataclass
from typing import Literal


ExecutionMode = Literal["reasoning", "tool"]


@dataclass(frozen=True, slots=True)
class ActionContract:
    agent_type: str
    action: str
    execution_mode: ExecutionMode
    tool_name: str | None = None
    requires_confirmation: bool = False


# Trusted backend configuration.
# Planner output cannot create or override action contracts.
_ACTIONS = (
    # General reasoning
    ActionContract("general", "general.answer", "reasoning"),
    ActionContract("general", "respond", "reasoning"),
    ActionContract("general", "analyze", "reasoning"),
    ActionContract("general", "summarize", "reasoning"),
    ActionContract("general", "process", "reasoning"),

    # Research reasoning
    ActionContract("research", "research_topic", "reasoning"),
    ActionContract("research", "research.analyze", "reasoning"),
    ActionContract("research", "research.summarize", "reasoning"),

    # Coding reasoning
    ActionContract("coding", "coding.generate", "reasoning"),
    ActionContract("coding", "write_code", "reasoning"),
    ActionContract("coding", "code_review", "reasoning"),
    ActionContract("coding", "debug_code", "reasoning"),

    # Content generation: Toolkit only
    ActionContract(
        "content",
        "content.generate",
        "tool",
        tool_name="content.generate",
    ),
    # Backward compatibility with existing workflows
    ActionContract(
        "content",
        "generate",
        "tool",
        tool_name="content.generate",
    ),

    # Creative Studio: Toolkit-managed execution
    ActionContract(
        "creative_studio",
        "content.generate",
        "tool",
        tool_name="content.generate",
    ),
    ActionContract(
        "creative_studio",
        "generate",
        "tool",
        tool_name="content.generate",
    ),
    ActionContract(
        "creative_studio",
        "creative_studio.research",
        "tool",
        tool_name="creative_studio.research",
    ),
    ActionContract(
        "creative_studio",
        "research",
        "tool",
        tool_name="creative_studio.research",
    ),

    # Social media reasoning
    ActionContract("social_media", "social_media.strategy", "reasoning"),
    ActionContract("social_media", "create_content_calendar", "reasoning"),
    ActionContract("social_media", "draft_social_post", "reasoning"),
    ActionContract(
        "social_media",
        "gmail.list_messages",
        "tool",
        tool_name="gmail.list_messages",
    ),
        ActionContract(
        "social_media",
        "gmail.process_message",
        "tool",
        tool_name="gmail.process_message",
    ),

    ActionContract(
        "social_media",
        "gmail.create_reply_draft",
        "tool",
        tool_name="gmail.create_reply_draft",
    ),
    ActionContract(
        "social_media",
        "gmail.send_draft",
        "tool",
        tool_name="gmail.send_draft",
        requires_confirmation=True,
    ),
    # Social media publishing: unavailable until a real tool is connected
    ActionContract(
        "social_media",
        "publish_content",
        "tool",
        tool_name="social_media.publish",
        requires_confirmation=True,
    ),

    # Data analysis reasoning
    ActionContract("data_analysis", "analyze_data", "reasoning"),
    ActionContract("data_analysis", "data_analysis.analyze", "reasoning"),

    # File management
    ActionContract("file_management", "plan_file_organization", "reasoning"),
    ActionContract(
        "file_management",
        "file_management.write_file",
        "tool",
        tool_name="filesystem.write",
    ),
    ActionContract(
        "file_management",
        "file_management.delete_file",
        "tool",
        tool_name="filesystem.delete",
        requires_confirmation=True,
    ),

    # Automation
    ActionContract("automation", "design_workflow", "reasoning"),
    ActionContract(
        "automation",
        "automation.schedule",
        "tool",
        tool_name="automation.schedule",
        requires_confirmation=True,
    ),

    # Browser
    ActionContract("browser", "analyze_supplied_webpage", "reasoning"),
    ActionContract(
        "browser",
        "browser.search",
        "tool",
        tool_name="browser.search",
    ),
    ActionContract(
        "browser",
        "browser.navigate",
        "tool",
        tool_name="browser.navigate",
    ),

    # Communication
    ActionContract("communication", "draft_email", "reasoning"),
    ActionContract("communication", "draft_message", "reasoning"),
    ActionContract(
        "communication",
        "send_email",
        "tool",
        tool_name="email.send",
        requires_confirmation=True,
    ),
    ActionContract(
        "communication",
        "send_message",
        "tool",
        tool_name="messaging.send",
        requires_confirmation=True,
    ),
)


ACTION_CONTRACTS = {
    (contract.agent_type, contract.action): contract
    for contract in _ACTIONS
}


def get_action_contract(
    agent_type: str,
    action: str,
) -> ActionContract | None:
    """
    Return the trusted contract for an exact agent/action pair.

    Unknown actions fail closed. No fuzzy matching is performed.
    """

    if not isinstance(agent_type, str):
        return None

    if not isinstance(action, str):
        return None

    normalized_agent = agent_type.strip().lower()
    normalized_action = action.strip().lower()

    if not normalized_agent or not normalized_action:
        return None

    return ACTION_CONTRACTS.get(
        (normalized_agent, normalized_action)
    )


def list_action_contracts() -> tuple[ActionContract, ...]:
    """Return an immutable snapshot of registered contracts."""

    return tuple(_ACTIONS)

