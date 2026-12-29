
import logging

from django.db import transaction

from ai_engine.services.llm_router import LLMRouter
from toolkit.models import Tool
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import (
    ToolDefinition,
    ToolNotFound,
)


logger = logging.getLogger(__name__)

CONTENT_TOOL_NAME = "content.generate"


class BuiltinToolRegistrationError(Exception):
    """Raised when a built-in tool cannot be registered."""


def _content_generate_handler(*, user, input_data):
    """
    Generate professional content using the configured LLM provider.
    """

    if not isinstance(input_data, dict):
        raise ValueError("input_data must be a dictionary.")

    prompt = input_data.get("prompt")

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("A non-empty prompt is required.")

    if len(prompt) > 15000:
        raise ValueError("Prompt cannot exceed 15000 characters.")

    content_type = input_data.get("content_type", "general")
    tone = input_data.get("tone", "professional")
    language = input_data.get("language", "same_as_prompt")
    audience = input_data.get("audience", "general audience")
    keywords = input_data.get("keywords", [])
    length = input_data.get("length", "medium")
    provider_name = input_data.get("provider")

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

    allowed_lengths = {
        "short",
        "medium",
        "long",
    }

    if not isinstance(content_type, str) or content_type not in allowed_types:
        raise ValueError("Unsupported content_type.")

    if not isinstance(tone, str) or len(tone) > 100:
        raise ValueError("Invalid tone.")

    if not isinstance(language, str) or len(language) > 50:
        raise ValueError("Invalid language.")

    if not isinstance(audience, str) or len(audience) > 200:
        raise ValueError("Invalid audience.")

    if not isinstance(length, str) or length not in allowed_lengths:
        raise ValueError("Unsupported content length.")

    if not isinstance(keywords, list) or len(keywords) > 30:
        raise ValueError(
            "keywords must be a list with at most 30 items."
        )

    if any(
        not isinstance(keyword, str) or len(keyword) > 100
        for keyword in keywords
    ):
        raise ValueError(
            "Each keyword must be a string of at most 100 characters."
        )

    if provider_name is not None and provider_name not in {
        "zai",
        "cloudflare",
    }:
        raise ValueError("Unsupported LLM provider.")

    system_prompt = """
You are OMNI AI's professional content generation engine.

Your responsibilities:
- Generate accurate, useful, high-quality content.
- Follow the user's requested content type and purpose.
- Respect the requested language, tone, audience, and length.
- Organize long content with clear headings when appropriate.
- Avoid fabricated facts, statistics, citations, and sources.
- Do not claim that content has been published or sent.
- Return the generated content directly without unnecessary commentary.
"""

    keywords_text = ", ".join(keywords) if keywords else "None"

    generation_prompt = f"""
Generate the requested content using the following specifications.

USER REQUEST:
{prompt.strip()}

CONTENT TYPE:
{content_type}

TONE:
{tone}

LANGUAGE:
{language}

TARGET AUDIENCE:
{audience}

KEYWORDS:
{keywords_text}

LENGTH:
{length}

Create the best possible result while following all specifications.
"""

    router = LLMRouter()

    generated_content = router.generate_cloud(
        prompt=generation_prompt,
        system_prompt=system_prompt,
        provider_name=provider_name,
    )

    if (
        not isinstance(generated_content, str)
        or not generated_content.strip()
    ):
        raise RuntimeError(
            "The LLM provider returned empty content."
        )

    logger.info(
        "Content generated successfully. User ID=%s, Type=%s",
        user.pk,
        content_type,
    )

    return {
        "content": generated_content.strip(),
        "content_type": content_type,
        "tone": tone,
        "language": language,
        "length": length,
    }


def register_builtin_tools():
    """
    Register built-in tools in the database and shared runtime registry.

    Safe to call repeatedly. Existing database records are not duplicated
    or silently overwritten.
    """

    definition = ToolDefinition(
        name=CONTENT_TOOL_NAME,
        display_name="Content Generator",
        description=(
            "Generate articles, social media content, advertisements, "
            "emails, reports and product descriptions using an LLM."
        ),
        category="content",
        risk_level=Tool.RiskLevel.LOW,
        requires_confirmation=False,
        handler=_content_generate_handler,
    )

    with transaction.atomic():
        tool, created = Tool.objects.get_or_create(
            name=definition.name,
            defaults={
                "display_name": definition.display_name,
                "description": definition.description,
                "category": definition.category,
                "risk_level": definition.risk_level,
                "is_enabled": True,
                "requires_confirmation": definition.requires_confirmation,
            },
        )

        if not created:
            expected_values = {
                "display_name": definition.display_name,
                "category": definition.category,
                "risk_level": definition.risk_level,
            }

            for field, expected in expected_values.items():
                if getattr(tool, field) != expected:
                    raise BuiltinToolRegistrationError(
                        f"Existing tool '{definition.name}' has an "
                        f"unexpected {field} value."
                    )

        try:
            tool_registry.get_handler(definition.name)

        except ToolNotFound:
            tool_registry.register_existing(definition)

    logger.info(
        "Built-in tool registered. Name=%s, Created=%s",
        definition.name,
        created,
    )

    return tool
