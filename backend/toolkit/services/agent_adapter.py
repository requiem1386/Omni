
import logging

from ai_engine.agents.registry import AgentRegistry
from ai_engine.agents.action_contracts import get_action_contract

from toolkit.services.bootstrap import initialize_builtin_tools
from toolkit.services.execution_engine import (
    ToolExecutionEngine,
    ToolExecutionError,
)
from toolkit.services.permission_engine import PermissionDenied
from toolkit.services.registry_instance import tool_registry


logger = logging.getLogger(__name__)


class AgentAdapterError(Exception):
    """Raised when an agent cannot be connected to the toolkit."""


class AgentToolkitAdapter:
    """
    Secure bridge between AgentCore and Toolkit.

    AgentRegistry stores reasoning handlers.
    ToolRegistry stores executable tools.
    All tool execution passes through ToolExecutionEngine.
    """

    ACTION_MAPPING = {
        "content": {
            "content.generate": "content.generate",
            "generate": "content.generate",
            "generate_content": "content.generate",
            "create_content": "content.generate",
            "write": "content.generate",
            "write_content": "content.generate",
            "generate_text": "content.generate",
            "create_article": "content.generate",
            "write_article": "content.generate",
            "create_caption": "content.generate",
            "generate_caption": "content.generate",
            "generate_instagram_caption": "content.generate",
            "create_instagram_caption": "content.generate",
            "write_instagram_caption": "content.generate",
            "generate_social_media_content": "content.generate",
            "create_social_media_post": "content.generate",
            "generate_post": "content.generate",
            "write_post": "content.generate",
            "generate_blog": "content.generate",
            "create_blog": "content.generate",
            "generate_email": "content.generate",
            "write_email": "content.generate",
            "generate_report": "content.generate",
            "create_report": "content.generate",
            "generate_advertisement": "content.generate",
            "create_advertisement": "content.generate",
            "generate_product_description": "content.generate",
        },
        "creative_studio": {
            "content.generate": "content.generate",
            "generate": "content.generate",
            "creative_studio.research": "creative_studio.research",
            "research": "creative_studio.research",
        },
        "browser": {
            "browser.search": "browser.search",
            "browser.navigate": "browser.navigate",
        },
        "social_media": {
            "gmail.list_messages": "gmail.list_messages",
            "gmail.process_message": "gmail.process_message",
            "gmail.create_reply_draft": "gmail.create_reply_draft",
        },
    }

    LANGUAGE_MAPPING = {
        "fa": "Persian",
        "en": "English",
        "de": "German",
        "fr": "French",
        "es": "Spanish",
        "ar": "Arabic",
    }

    PLATFORM_MAPPING = {
        "instagram": "social_media",
        "telegram": "social_media",
        "linkedin": "social_media",
        "twitter": "social_media",
        "facebook": "social_media",
        "x": "social_media",
    }

    def __init__(self, execution_engine=None):
        self.execution_engine = execution_engine or ToolExecutionEngine(
            registry=tool_registry
        )

    @staticmethod
    def _normalize_action(action):
        if not isinstance(action, str):
            return ""

        return (
            action.strip()
            .lower()
            .replace("-", "_")
            .replace(" ", "_")
        )

    def resolve_tool(self, agent_type, action):
        """Resolve only explicitly allowlisted agent actions."""
        mapping = self.ACTION_MAPPING.get(agent_type, {})
        return mapping.get(self._normalize_action(action))

    def create_handler(self, agent_type):
        """Create a Toolkit handler for AgentCore."""
        if agent_type not in self.ACTION_MAPPING:
            raise AgentAdapterError(
                f"No toolkit mapping exists for agent: {agent_type}"
            )

        def handler(*, user, step, context=None, previous_results=None):
            return self.execute_step(
                user=user,
                step=step,
                context=context or {},
                previous_results=previous_results or {},
            )

        handler.toolkit_managed = True
        handler.toolkit_agent_type = agent_type
        handler.toolkit_action_mapping = dict(
            self.ACTION_MAPPING[agent_type]
        )
        return handler

    @staticmethod
    def _get_step_input(step):
        value = getattr(step, "input_data", None)
        return dict(value) if isinstance(value, dict) else {}

    def _build_content_input(self, step):
        input_data = self._get_step_input(step)

        prompt = input_data.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            topic = input_data.get("topic", "")
            description = getattr(step, "description", "") or ""

            prompt_parts = []

            if isinstance(topic, str) and topic.strip():
                prompt_parts.append(f"Content topic: {topic[:1000]}")

            if isinstance(description, str) and description.strip():
                prompt_parts.append(
                    f"Task description: {description[:5000]}"
                )

            if not prompt_parts:
                prompt_parts.append(
                    "Generate useful professional content."
                )

            input_data["prompt"] = "\n".join(prompt_parts)
        else:
            input_data["prompt"] = prompt[:12000]

        language = input_data.get("language")
        if isinstance(language, str):
            input_data["language"] = self.LANGUAGE_MAPPING.get(
                language.lower(),
                language[:50],
            )

        platform = input_data.get("platform")
        if isinstance(platform, str):
            mapped_type = self.PLATFORM_MAPPING.get(
                platform.strip().lower()
            )
            if mapped_type:
                input_data["content_type"] = mapped_type

        allowed_types = {
            "general",
            "article",
            "blog",
            "social_media",
            "advertisement",
            "product_description",
            "email",
            "report",
        }

        if input_data.get("content_type") not in allowed_types:
            input_data["content_type"] = "general"

        tone = input_data.get("tone")
        if isinstance(tone, str):
            input_data["tone"] = tone[:100]
        else:
            input_data.pop("tone", None)

        if input_data.get("length") not in {"short", "medium", "long"}:
            input_data["length"] = "medium"

        keywords = input_data.get("keywords", [])
        if isinstance(keywords, str):
            keywords = [keywords]
        elif not isinstance(keywords, list):
            keywords = []

        input_data["keywords"] = [
            item[:100]
            for item in keywords[:30]
            if isinstance(item, str)
        ]

        audience = input_data.get("audience")
        if isinstance(audience, str):
            input_data["audience"] = audience[:500]
        else:
            input_data.pop("audience", None)

        allowed_fields = {
            "prompt",
            "content_type",
            "tone",
            "language",
            "audience",
            "keywords",
            "length",
            "provider",
        }

        return {
            key: value
            for key, value in input_data.items()
            if key in allowed_fields
        }

    def _build_browser_input(self, step, tool_name):
        input_data = self._get_step_input(step)

        if tool_name == "browser.search":
            query = (
                input_data.get("query")
                or input_data.get("search_query")
                or input_data.get("prompt")
            )

            if not isinstance(query, str) or not query.strip():
                query = getattr(step, "description", "") or ""

            max_results = input_data.get("max_results", 5)

            if (
                isinstance(max_results, bool)
                or not isinstance(max_results, int)
            ):
                max_results = 5

            return {
                "query": query[:500] if isinstance(query, str) else "",
                "max_results": max(1, min(max_results, 10)),
            }

        if tool_name == "browser.navigate":
            url = (
                input_data.get("url")
                or input_data.get("page_url")
            )

            max_chars = input_data.get("max_chars", 8000)

            if (
                isinstance(max_chars, bool)
                or not isinstance(max_chars, int)
            ):
                max_chars = 8000

            return {
                "url": url[:2048] if isinstance(url, str) else "",
                "max_chars": max(500, min(max_chars, 12000)),
            }

        return {}

    def _build_research_input(self, step):
        data = self._get_step_input(step)

        query = (
            data.get("query")
            or data.get("topic")
            or data.get("prompt")
            or getattr(step, "description", "")
        )

        if not isinstance(query, str):
            query = ""

        max_sources = data.get("max_sources", 5)
        if (
            isinstance(max_sources, bool)
            or not isinstance(max_sources, int)
        ):
            max_sources = 5

        language = data.get("language", "Persian")
        if not isinstance(language, str) or not language.strip():
            language = "Persian"

        provider = data.get("provider")
        if provider not in {"zai", "cloudflare"}:
            provider = None

        result = {
            "query": query[:2000],
            "max_sources": max(1, min(max_sources, 5)),
            "language": language[:50],
        }

        if provider is not None:
            result["provider"] = provider

        return result

    def _build_tool_input(self, step, tool_name):
        if tool_name == "content.generate":
            return self._build_content_input(step)

        if tool_name == "creative_studio.research":
            return self._build_research_input(step)

        if tool_name in {"browser.search", "browser.navigate"}:
            return self._build_browser_input(step, tool_name)

        if tool_name == "gmail.list_messages":
            data = self._get_step_input(step)
            max_results = data.get("max_results", 25)
            return {
                "connection_id": data.get("connection_id"),
                "max_results": max_results,
            }
        if tool_name == "gmail.send_draft":
            data = self._get_step_input(step)
            return {
                "draft_id": data.get("draft_id"),
                "payload_sha256": data.get("payload_sha256"),
            }
        if tool_name == "gmail.process_message":
            data = self._get_step_input(step)
            return {
                "connection_id": data.get("connection_id"),
                "message_id": data.get("message_id"),
            }

        if tool_name == "gmail.create_reply_draft":
            data = self._get_step_input(step)
            return {
                "connection_id": data.get("connection_id"),
                "message_id": data.get("message_id"),
            }

        return {}

    def execute_step(
        self,
        *,
        user,
        step,
        context=None,
        previous_results=None,
    ):
        """Execute a mapped action through Toolkit's secure engine."""
        tool_name = self.resolve_tool(
            step.agent_type,
            step.action,
        )

        if not tool_name:
            logger.warning(
                "Unsupported agent action. Agent=%s Action=%s",
                step.agent_type,
                step.action,
            )
            return {
                "status": "unsupported_action",
                "agent_type": step.agent_type,
                "action": step.action,
                "message": "This agent action is not connected to a tool.",
            }

        input_data = self._build_tool_input(step, tool_name)

        try:
            contract = get_action_contract(
                step.agent_type,
                step.action,
            )

            if contract is None or contract.execution_mode != "tool":
                return {
                    "status": "unsupported_action",
                    "agent_type": step.agent_type,
                    "action": step.action,
                    "message": "No executable tool contract exists for this action.",
                }

            if contract.tool_name != tool_name:
                return {
                    "status": "unsupported_action",
                    "agent_type": step.agent_type,
                    "action": step.action,
                    "message": "The mapped tool does not match its action contract.",
                }

            force_confirmation = (
                getattr(step, "requires_confirmation", False) is True
                or contract.requires_confirmation is True
            )

            result = self.execution_engine.execute(
                user=user,
                tool_name=tool_name,
                input_data=input_data,
                force_confirmation=force_confirmation,
            )

            if not isinstance(result, dict):
                raise ToolExecutionError(
                    "Toolkit returned an invalid execution result."
                )

            return result

        except PermissionDenied:
            logger.warning(
                "Agent tool execution denied. Agent=%s Tool=%s UserID=%s",
                step.agent_type,
                tool_name,
                getattr(user, "pk", None),
            )
            return {
                "status": "denied",
                "tool": tool_name,
                "message": "You do not have permission to use this tool.",
            }

        except ToolExecutionError as exc:
            logger.warning(
                "Agent tool execution failed. Agent=%s Tool=%s ErrorType=%s",
                step.agent_type,
                tool_name,
                type(exc).__name__,
            )
            return {
                "status": "failed",
                "tool": tool_name,
                "message": "Tool execution failed.",
            }

        except Exception as exc:
            logger.exception(
                "Unexpected adapter error. Agent=%s Tool=%s ErrorType=%s",
                step.agent_type,
                tool_name,
                type(exc).__name__,
            )
            return {
                "status": "failed",
                "tool": tool_name,
                "message": "Tool execution failed.",
            }

    def execute_approved_confirmation(self, *, user, confirmation_id):
        """Execute a previously approved confirmation."""
        if not getattr(user, "is_authenticated", False):
            raise AgentAdapterError("Authentication is required.")

        if (
            not isinstance(confirmation_id, str)
            or not confirmation_id.strip()
        ):
            raise AgentAdapterError(
                "A valid confirmation ID is required."
            )

        try:
            result = self.execution_engine.execute_approved_confirmation(
                user=user,
                confirmation_id=confirmation_id,
            )
        except PermissionDenied as exc:
            logger.warning(
                "Approved tool execution denied. UserID=%s",
                getattr(user, "pk", None),
            )
            raise AgentAdapterError(
                "Approved tool execution was denied."
            ) from exc
        except ToolExecutionError as exc:
            logger.warning(
                "Approved tool execution failed. UserID=%s ErrorType=%s",
                getattr(user, "pk", None),
                type(exc).__name__,
            )
            raise AgentAdapterError(
                "Approved tool execution could not be completed."
            ) from exc

        if not isinstance(result, dict):
            raise AgentAdapterError(
                "Toolkit returned an invalid execution result."
            )

        if result.get("status") != "success":
            raise AgentAdapterError(
                "Approved tool execution did not succeed."
            )

        logger.info(
            "Approved agent tool execution completed. UserID=%s Tool=%s",
            user.pk,
            result.get("tool", ""),
        )

        return result

    def attach_to_registry(self, agent_registry):
        """
        Initialize built-in tools and validate mapped agent definitions.

        This method never replaces reasoning handlers in AgentRegistry.
        """
        if not isinstance(agent_registry, AgentRegistry):
            raise AgentAdapterError(
                "agent_registry must be an AgentRegistry instance."
            )

        initialize_builtin_tools()
        available_agents = []

        for agent_type in self.ACTION_MAPPING:
            try:
                definition = agent_registry.get(agent_type)
            except Exception as exc:
                raise AgentAdapterError(
                    f"Agent '{agent_type}' is not available."
                ) from exc

            if not definition.enabled:
                logger.warning(
                    "Toolkit agent is disabled. Agent=%s",
                    agent_type,
                )
                continue

            available_agents.append(agent_type)

        logger.info(
            "Toolkit initialized. Available agents=%s",
            available_agents,
        )

        return available_agents

