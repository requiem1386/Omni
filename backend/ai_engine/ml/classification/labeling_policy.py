
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IntentPolicy:
    label: str
    responsibility: str
    positive_indicators: tuple[str, ...]
    exclusion_rules: tuple[str, ...]


INTENT_POLICIES: dict[str, IntentPolicy] = {
    "general": IntentPolicy(
        label="general",
        responsibility=(
            "Answer general knowledge questions and explain concepts "
            "without requiring external research or specialized execution."
        ),
        positive_indicators=(
            "explain a general concept",
            "answer a factual knowledge question",
            "describe how something works",
            "provide a general learning recommendation",
        ),
        exclusion_rules=(
            "External web navigation or information retrieval belongs to browser.",
            "Academic literature reviews belong to research.",
            "Structured numerical analysis belongs to data_analysis.",
        ),
    ),

    "research": IntentPolicy(
        label="research",
        responsibility=(
            "Conduct evidence-based investigations, literature reviews, "
            "academic source comparisons, and research synthesis."
        ),
        positive_indicators=(
            "conduct a literature review",
            "compare academic studies",
            "evaluate scientific evidence",
            "investigate a topic using credible sources",
        ),
        exclusion_rules=(
            "Simple website navigation belongs to browser.",
            "General explanations without investigation belong to general.",
            "Numerical dataset analysis belongs to data_analysis.",
        ),
    ),

    "browser": IntentPolicy(
        label="browser",
        responsibility=(
            "Navigate websites, search the web, open URLs, extract page "
            "information, follow links, and retrieve online information."
        ),
        positive_indicators=(
            "search the web",
            "open a website or URL",
            "navigate a web page",
            "extract information from web pages",
            "find official online documentation",
            "retrieve current online information",
        ),
        exclusion_rules=(
            "Academic investigation and evidence synthesis belong to research.",
            "Writing content from supplied material belongs to content.",
            "Statistical analysis of structured data belongs to data_analysis.",
        ),
    ),

    "content": IntentPolicy(
        label="content",
        responsibility=(
            "Create, rewrite, translate, summarize, edit, and structure "
            "general written content."
        ),
        positive_indicators=(
            "write an article",
            "rewrite a paragraph",
            "translate a document",
            "summarize supplied material",
            "proofread and edit text",
        ),
        exclusion_rules=(
            "Platform-specific social media campaigns belong to social_media.",
            "Academic investigation belongs to research.",
            "Web page retrieval belongs to browser.",
        ),
    ),

    "social_media": IntentPolicy(
        label="social_media",
        responsibility=(
            "Plan and create platform-specific social media content, "
            "campaigns, publishing schedules, and engagement strategies."
        ),
        positive_indicators=(
            "create an Instagram post or carousel",
            "write a platform-specific caption",
            "plan a social media campaign",
            "create a posting calendar",
            "suggest engagement strategies",
            "prepare social media stories or reels",
        ),
        exclusion_rules=(
            "General articles without a social platform target belong to content.",
            "Website navigation belongs to browser.",
            "General marketing reports based on numerical data belong to data_analysis.",
        ),
    ),

    "data_analysis": IntentPolicy(
        label="data_analysis",
        responsibility=(
            "Analyze structured datasets, calculate statistics, identify "
            "patterns, create visualizations, and evaluate numerical models."
        ),
        positive_indicators=(
            "calculate statistical metrics",
            "analyze CSV or tabular data",
            "calculate correlations",
            "detect numerical outliers",
            "create data visualizations",
            "evaluate machine learning metrics",
        ),
        exclusion_rules=(
            "Extracting information from websites belongs to browser.",
            "Comparing scientific literature belongs to research.",
            "Writing general explanatory articles belongs to content.",
        ),
    ),

    "coding": IntentPolicy(
        label="coding",
        responsibility=(
            "Write, debug, explain, refactor, test, and optimize software code."
        ),
        positive_indicators=(
            "write code",
            "debug an error",
            "refactor a function",
            "implement a software feature",
            "write automated tests",
        ),
        exclusion_rules=(
            "General programming concept explanations belong to general.",
            "Statistical dataset analysis belongs to data_analysis.",
        ),
    ),

    "automation": IntentPolicy(
        label="automation",
        responsibility=(
            "Automate repeatable tasks, execute scheduled operations, "
            "and coordinate automated processes."
        ),
        positive_indicators=(
            "schedule a recurring task",
            "automate a workflow",
            "execute a task at a specified time",
            "trigger an automated process",
        ),
        exclusion_rules=(
            "Writing code without an automation objective belongs to coding.",
            "Website navigation belongs to browser.",
        ),
    ),

    "file_management": IntentPolicy(
        label="file_management",
        responsibility=(
            "Organize, search, rename, move, convert, and manage files "
            "and directories."
        ),
        positive_indicators=(
            "organize files",
            "rename documents",
            "find a file",
            "move or copy files",
            "manage directories",
        ),
        exclusion_rules=(
            "Analyzing numerical file contents belongs to data_analysis.",
            "Writing software to manage files belongs to coding.",
        ),
    ),

    "communication": IntentPolicy(
        label="communication",
        responsibility=(
            "Prepare and manage communications such as emails, messages, "
            "replies, and correspondence."
        ),
        positive_indicators=(
            "draft an email",
            "reply to a message",
            "prepare correspondence",
            "write a professional response",
        ),
        exclusion_rules=(
            "General articles belong to content.",
            "Platform-specific social media posts belong to social_media.",
        ),
    ),
}


def get_intent_policy(label: str) -> IntentPolicy:
    normalized_label = label.strip().lower()

    try:
        return INTENT_POLICIES[normalized_label]
    except KeyError as exc:
        raise ValueError(
            f"Unsupported intent label: {label!r}"
        ) from exc


def validate_intent_policies() -> dict:
    from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES

    policy_labels = set(INTENT_POLICIES)
    supported_labels = set(SUPPORTED_AGENT_TYPES)

    missing = sorted(supported_labels - policy_labels)
    unsupported = sorted(policy_labels - supported_labels)

    return {
        "valid": not missing and not unsupported,
        "policy_count": len(INTENT_POLICIES),
        "missing_policies": missing,
        "unsupported_policies": unsupported,
    }
