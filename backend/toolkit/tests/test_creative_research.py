from unittest.mock import patch

from django.test import SimpleTestCase

from toolkit.services.creative_research import (
    CreativeResearchError,
    RESEARCH_TOOL_NAME,
    _normalize_url,
    _validate_input,
    _collect_sources,
    _creative_research_handler,
)


class CreativeResearchValidationTests(SimpleTestCase):

    def test_tool_name(self):
        self.assertEqual(RESEARCH_TOOL_NAME, "creative_studio.research")

    def test_normalizes_url_and_removes_fragment(self):
        self.assertEqual(
            _normalize_url("HTTPS://Example.com/path/#section"),
            "https://example.com/path",
        )

    def test_rejects_empty_query(self):
        with self.assertRaises(CreativeResearchError):
            _validate_input({"query": " "})

    def test_rejects_boolean_source_count(self):
        with self.assertRaises(CreativeResearchError):
            _validate_input({"query": "AI", "max_sources": True})

    def test_rejects_source_count_above_limit(self):
        with self.assertRaises(CreativeResearchError):
            _validate_input({"query": "AI", "max_sources": 6})

    def test_rejects_non_cloud_provider(self):
        with self.assertRaises(CreativeResearchError):
            _validate_input({"query": "AI", "provider": "ollama"})

    def test_accepts_valid_input(self):
        self.assertEqual(
            _validate_input({
                "query": "Recent AI research",
                "max_sources": 3,
                "language": "English",
                "provider": "cloudflare",
            }),
            ("Recent AI research", 3, "English", "cloudflare"),
        )


class CreativeResearchCollectionTests(SimpleTestCase):

    @patch("toolkit.services.creative_research._browser_navigate_handler")
    @patch("toolkit.services.creative_research._browser_search_handler")
    def test_collects_sources_and_removes_duplicate_urls(
        self,
        mock_search,
        mock_navigate,
    ):
        mock_search.return_value = {
            "results": [
                {
                    "title": "First",
                    "url": "https://example.com/article#one",
                    "snippet": "Snippet",
                },
                {
                    "title": "Duplicate",
                    "url": "https://example.com/article#two",
                    "snippet": "Duplicate snippet",
                },
            ]
        }
        mock_navigate.return_value = {
            "url": "https://example.com/article",
            "title": "Article",
            "content": "Research content",
        }

        sources = _collect_sources(
            user=None,
            query="AI research",
            max_sources=5,
        )

        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["content"], "Research content")
        self.assertEqual(mock_navigate.call_count, 1)

    @patch("toolkit.services.creative_research._browser_navigate_handler")
    @patch("toolkit.services.creative_research._browser_search_handler")
    def test_fails_when_no_page_is_readable(
        self,
        mock_search,
        mock_navigate,
    ):
        from toolkit.services.browser_tools import BrowserToolError

        mock_search.return_value = {
            "results": [
                {
                    "title": "Unavailable",
                    "url": "https://example.com/article",
                    "snippet": "Snippet",
                }
            ]
        }
        mock_navigate.side_effect = BrowserToolError("Unavailable")

        with self.assertRaises(CreativeResearchError):
            _collect_sources(
                user=None,
                query="AI research",
                max_sources=5,
            )


class CreativeResearchHandlerTests(SimpleTestCase):

    @patch("toolkit.services.creative_research.LLMRouter")
    @patch("toolkit.services.creative_research._collect_sources")
    def test_generates_report_with_cloud_only_router(
        self,
        mock_collect,
        mock_router_class,
    ):
        mock_collect.return_value = [
            {
                "id": 1,
                "title": "Source",
                "url": "https://example.com",
                "content": "Verified source content",
            }
        ]
        mock_router_class.return_value.generate_cloud.return_value = (
            "Research report [Source 1]"
        )

        result = _creative_research_handler(
            user=None,
            input_data={
                "query": "AI research",
                "language": "English",
                "provider": "cloudflare",
            },
        )

        self.assertEqual(result["report"], "Research report [Source 1]")
        self.assertEqual(result["source_count"], 1)
        self.assertEqual(result["provider_mode"], "cloud_only")
        mock_router_class.return_value.generate_cloud.assert_called_once()

    @patch("toolkit.services.creative_research.LLMRouter")
    @patch("toolkit.services.creative_research._collect_sources")
    def test_does_not_return_empty_cloud_report(
        self,
        mock_collect,
        mock_router_class,
    ):
        mock_collect.return_value = [
            {
                "id": 1,
                "title": "Source",
                "url": "https://example.com",
                "content": "Verified source content",
            }
        ]
        mock_router_class.return_value.generate_cloud.return_value = " "

        with self.assertRaises(CreativeResearchError):
            _creative_research_handler(
                user=None,
                input_data={"query": "AI research"},
            )
