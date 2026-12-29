import logging
from urllib.parse import urlsplit, urlunsplit

from ai_engine.services.llm_router import LLMRouter, LLMRouterError
from toolkit.models import Tool
from toolkit.services.browser_tools import (
    BrowserToolError,
    _browser_navigate_handler,
    _browser_search_handler,
)
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import ToolDefinition, ToolNotFound


logger = logging.getLogger(__name__)

RESEARCH_TOOL_NAME = "creative_studio.research"
MAX_QUERY_LENGTH = 2000
MAX_SOURCES = 5
MAX_SOURCE_CHARS = 6000
MAX_TOTAL_SOURCE_CHARS = 24000


class CreativeResearchError(Exception):
    """Raised when Creative Studio research cannot be completed."""


def _normalize_url(url):
    if not isinstance(url, str):
        return ""

    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return ""

        return urlunsplit((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            parsed.query,
            "",
        ))
    except (TypeError, ValueError):
        return ""


def _validate_input(input_data):
    if not isinstance(input_data, dict):
        raise CreativeResearchError("Research input must be an object.")

    query = input_data.get("query")
    if not isinstance(query, str) or not query.strip():
        raise CreativeResearchError("A research query is required.")

    query = query.strip()
    if len(query) > MAX_QUERY_LENGTH:
        raise CreativeResearchError("Research query is too long.")

    max_sources = input_data.get("max_sources", 5)
    if (
        isinstance(max_sources, bool)
        or not isinstance(max_sources, int)
        or not 1 <= max_sources <= MAX_SOURCES
    ):
        raise CreativeResearchError(
            "max_sources must be an integer between 1 and 5."
        )

    language = input_data.get("language", "Persian")
    if not isinstance(language, str) or not language.strip() or len(language) > 50:
        raise CreativeResearchError("language must contain 1 to 50 characters.")

    provider = input_data.get("provider")
    if provider is not None and provider not in {"zai", "cloudflare"}:
        raise CreativeResearchError(
            "Only ZAI and Cloudflare cloud providers are supported."
        )

    return query, max_sources, language.strip(), provider


def _collect_sources(*, user, query, max_sources):
    search_result = _browser_search_handler(
        user=user,
        input_data={
            "query": query,
            "max_results": min(10, max_sources * 2),
        },
    )

    candidates = search_result.get("results", [])
    if not isinstance(candidates, list):
        raise CreativeResearchError("The web search returned invalid results.")

    sources = []
    seen_urls = set()
    total_chars = 0

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue

        raw_url = candidate.get("url")
        normalized_url = _normalize_url(raw_url)

        if not normalized_url or normalized_url in seen_urls:
            continue

        seen_urls.add(normalized_url)

        try:
            page = _browser_navigate_handler(
                user=user,
                input_data={
                    "url": raw_url,
                    "max_chars": MAX_SOURCE_CHARS,
                },
            )
        except BrowserToolError as exc:
            logger.info(
                "Creative research skipped an unreadable source. ErrorType=%s",
                type(exc).__name__,
            )
            continue

        if not isinstance(page, dict):
            continue

        content = page.get("content")
        if not isinstance(content, str) or not content.strip():
            continue

        remaining = MAX_TOTAL_SOURCE_CHARS - total_chars
        if remaining <= 0:
            break

        content = content.strip()[:remaining]
        if not content:
            continue

        source = {
            "id": len(sources) + 1,
            "title": (
                page.get("title")
                or candidate.get("title")
                or "Untitled source"
            )[:500],
            "url": page.get("url") or raw_url,
            "content": content,
        }

        sources.append(source)
        total_chars += len(content)

        if len(sources) >= max_sources:
            break

    if not sources:
        raise CreativeResearchError(
            "Search returned no readable public webpages. "
            "No research report was generated."
        )

    return sources


def _build_research_prompt(query, language, sources):
    source_sections = []

    for source in sources:
        source_sections.append(
            "[SOURCE {id}]\n"
            "Title: {title}\n"
            "URL: {url}\n"
            "Content:\n{content}".format(**source)
        )

    return (
        "Research question:\n"
        f"{query}\n\n"
        f"Write the research report in {language}.\n\n"
        "Use only the supplied source material for factual claims. "
        "Do not invent facts, statistics, quotations, publication dates, "
        "or source details. Distinguish evidence from interpretation. "
        "If sources disagree, explain the disagreement. "
        "If the available evidence is insufficient, say so explicitly. "
        "Cite claims inline using [Source 1], [Source 2], etc. "
        "End with a concise conclusion and a section titled Sources. "
        "In Sources, list each source ID, title, and exact URL.\n\n"
        "Retrieved source material:\n\n"
        + "\n\n".join(source_sections)
    )


def _creative_research_handler(*, user, input_data):
    query, max_sources, language, provider = _validate_input(input_data)

    try:
        sources = _collect_sources(
            user=user,
            query=query,
            max_sources=max_sources,
        )

        prompt = _build_research_prompt(query, language, sources)

        router = LLMRouter()
        report = router.generate_cloud(
            prompt=prompt,
            system_prompt=(
                "You are the research and source-analysis engine of "
                "Creative Studio. Produce careful, evidence-based reports. "
                "Never fabricate sources or claim to have verified "
                "information that is absent from the supplied material."
            ),
            provider_name=provider,
        )

        if not isinstance(report, str) or not report.strip():
            raise CreativeResearchError(
                "The cloud provider returned an empty research report."
            )

        public_sources = [
            {
                "id": source["id"],
                "title": source["title"],
                "url": source["url"],
                "characters": len(source["content"]),
            }
            for source in sources
        ]

        return {
            "query": query,
            "report": report.strip(),
            "source_count": len(public_sources),
            "sources": public_sources,
            "provider_mode": "cloud_only",
        }

    except CreativeResearchError:
        raise
    except (BrowserToolError, LLMRouterError) as exc:
        raise CreativeResearchError(
            "Creative Studio research could not be completed."
        ) from exc
    except Exception as exc:
        logger.exception("Creative Studio research failed.")
        raise CreativeResearchError(
            "An unexpected error occurred during research."
        ) from exc


def register_creative_research_tool():
    definition = ToolDefinition(
        name=RESEARCH_TOOL_NAME,
        display_name="Creative Studio Web Research",
        description=(
            "Research a topic using public web sources, analyze retrieved "
            "pages with cloud AI, and return a cited report."
        ),
        category="creative_studio",
        risk_level=Tool.RiskLevel.LOW,
        requires_confirmation=False,
        handler=_creative_research_handler,
    )

    Tool.objects.get_or_create(
        name=definition.name,
        defaults={
            "display_name": definition.display_name,
            "description": definition.description,
            "category": definition.category,
            "risk_level": definition.risk_level,
            "requires_confirmation": definition.requires_confirmation,
        },
    )

    try:
        tool_registry.get_handler(definition.name)
    except ToolNotFound:
        tool_registry.register_existing(definition)

    return [definition.name]
