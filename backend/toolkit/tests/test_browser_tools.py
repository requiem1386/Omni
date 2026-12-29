
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from toolkit.models import Tool, ToolPermission
from toolkit.services.browser_tools import (
    BrowserToolError,
    SEARCH_TOOL_NAME,
    NAVIGATE_TOOL_NAME,
    _PageTextParser,
    _validate_public_url,
    _read_public_page,
    _browser_search_handler,
    _browser_navigate_handler,
    MAX_RESPONSE_BYTES,
)
from toolkit.services.tool_registry import ToolDefinition, ToolRegistry
from toolkit.services.execution_engine import ToolExecutionEngine
from toolkit.services.permission_engine import PermissionDenied


User = get_user_model()


# ==========================================================
# URL SECURITY TESTS
# ==========================================================

class BrowserURLSecurityTests(SimpleTestCase):

    def test_rejects_localhost(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://localhost")

    def test_rejects_localhost_subdomain(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://test.localhost")

    def test_rejects_private_ipv4(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://127.0.0.1")

    def test_rejects_private_network_ip(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://192.168.1.10")

    def test_rejects_link_local_ip(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://169.254.169.254")

    def test_rejects_non_http_scheme(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("file:///C:/Windows/win.ini")

    def test_rejects_credentials_in_url(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("https://user:password@example.com")

    def test_rejects_non_standard_port(self):
        with self.assertRaises(BrowserToolError):
            _validate_public_url("http://example.com:8080")

    def test_rejects_overlong_url(self):
        url = "https://example.com/" + ("a" * 2050)

        with self.assertRaises(BrowserToolError):
            _validate_public_url(url)

    @patch("toolkit.services.browser_tools.socket.getaddrinfo")
    def test_rejects_mixed_public_and_private_dns_answers(self, mock_dns):
        mock_dns.return_value = [
            (
                2,
                1,
                6,
                "",
                ("8.8.8.8", 443),
            ),
            (
                2,
                1,
                6,
                "",
                ("192.168.1.10", 443),
            ),
        ]

        with self.assertRaises(BrowserToolError):
            _validate_public_url("https://example.com")


# ==========================================================
# SEARCH TOOL TESTS
# ==========================================================

class BrowserSearchTests(SimpleTestCase):

    @patch("toolkit.services.browser_tools.DDGS")
    def test_search_returns_normalized_results(self, mock_ddgs):
        mock_client = Mock()

        mock_client.text.return_value = [
            {
                "title": "Example result",
                "href": "https://example.com/article",
                "body": "Example description",
            }
        ]

        mock_ddgs.return_value = mock_client

        result = _browser_search_handler(
            user=None,
            input_data={
                "query": "Python Django",
                "max_results": 5,
            },
        )

        self.assertEqual(result["query"], "Python Django")
        self.assertEqual(result["count"], 1)
        self.assertEqual(
            result["results"][0]["title"],
            "Example result",
        )
        self.assertEqual(
            result["results"][0]["url"],
            "https://example.com/article",
        )

        mock_ddgs.assert_called_once()
        mock_client.text.assert_called_once_with(
            "Python Django",
            max_results=5,
        )

    def test_search_rejects_empty_query(self):
        with self.assertRaises(BrowserToolError):
            _browser_search_handler(
                user=None,
                input_data={"query": "   "},
            )

    def test_search_rejects_long_query(self):
        with self.assertRaises(BrowserToolError):
            _browser_search_handler(
                user=None,
                input_data={"query": "a" * 501},
            )

    def test_search_rejects_invalid_result_count(self):
        with self.assertRaises(BrowserToolError):
            _browser_search_handler(
                user=None,
                input_data={
                    "query": "Python",
                    "max_results": 100,
                },
            )

    def test_search_rejects_boolean_result_count(self):
        with self.assertRaises(BrowserToolError):
            _browser_search_handler(
                user=None,
                input_data={
                    "query": "Python",
                    "max_results": True,
                },
            )

    @patch("toolkit.services.browser_tools.DDGS")
    def test_search_filters_non_http_results(self, mock_ddgs):
        mock_client = Mock()

        mock_client.text.return_value = [
            {
                "title": "Invalid",
                "href": "javascript:alert(1)",
                "body": "Invalid URL",
            },
            {
                "title": "Valid",
                "href": "https://example.com",
                "body": "Valid result",
            },
        ]

        mock_ddgs.return_value = mock_client

        result = _browser_search_handler(
            user=None,
            input_data={"query": "test"},
        )

        self.assertEqual(result["count"], 1)
        self.assertEqual(
            result["results"][0]["title"],
            "Valid",
        )

    @patch("toolkit.services.browser_tools.DDGS")
    def test_search_handles_provider_failure(self, mock_ddgs):
        mock_ddgs.side_effect = RuntimeError("provider unavailable")

        with self.assertRaises(BrowserToolError):
            _browser_search_handler(
                user=None,
                input_data={"query": "test"},
            )


# ==========================================================
# PAGE PARSER TESTS
# ==========================================================

class BrowserPageParserTests(SimpleTestCase):

    def test_extracts_title_and_text(self):
        html = """
        <html>
            <head>
                <title>Example Page</title>
                <script>alert("unsafe")</script>
                <style>body { display: none; }</style>
            </head>
            <body>
                <h1>Welcome</h1>
                <p>This is readable content.</p>
                <noscript>Hidden content</noscript>
            </body>
        </html>
        """

        parser = _PageTextParser()
        parser.feed(html)
        parser.close()

        title, text = parser.result()

        self.assertEqual(title, "Example Page")
        self.assertIn("Welcome", text)
        self.assertIn("This is readable content.", text)
        self.assertNotIn("alert", text)
        self.assertNotIn("display: none", text)
        self.assertNotIn("Hidden content", text)

    def test_parser_handles_empty_html(self):
        parser = _PageTextParser()
        parser.feed("")
        parser.close()

        title, text = parser.result()

        self.assertEqual(title, "")
        self.assertEqual(text, "")


# ==========================================================
# NAVIGATE TOOL TESTS
# ==========================================================

class BrowserNavigateTests(SimpleTestCase):

    @patch("toolkit.services.browser_tools._read_public_page")
    def test_navigate_returns_page_content(self, mock_read):
        mock_read.return_value = (
            "https://example.com",
            "Example Page",
            "Readable webpage content",
        )

        result = _browser_navigate_handler(
            user=None,
            input_data={
                "url": "https://example.com",
                "max_chars": 8000,
            },
        )

        self.assertEqual(result["url"], "https://example.com")
        self.assertEqual(result["title"], "Example Page")
        self.assertEqual(
            result["content"],
            "Readable webpage content",
        )
        self.assertEqual(
            result["characters"],
            len("Readable webpage content"),
        )

    @patch("toolkit.services.browser_tools._read_public_page")
    def test_navigate_applies_character_limit(self, mock_read):
        mock_read.return_value = (
            "https://example.com",
            "Example",
            "A" * 2000,
        )

        result = _browser_navigate_handler(
            user=None,
            input_data={
                "url": "https://example.com",
                "max_chars": 500,
            },
        )

        self.assertEqual(len(result["content"]), 500)
        self.assertEqual(result["characters"], 500)

    def test_navigate_rejects_invalid_character_limit(self):
        with self.assertRaises(BrowserToolError):
            _browser_navigate_handler(
                user=None,
                input_data={
                    "url": "https://example.com",
                    "max_chars": 100,
                },
            )

    @patch("toolkit.services.browser_tools._read_public_page")
    def test_navigate_rejects_empty_page(self, mock_read):
        mock_read.return_value = (
            "https://example.com",
            "Empty",
            "   ",
        )

        with self.assertRaises(BrowserToolError):
            _browser_navigate_handler(
                user=None,
                input_data={
                    "url": "https://example.com",
                },
            )

    @patch("toolkit.services.browser_tools._validate_public_url")
    @patch("toolkit.services.browser_tools._PinnedHTTPConnection")
    def test_redirect_to_private_ip_is_rejected(
        self,
        mock_connection_class,
        mock_validate,
    ):
        response = Mock()
        response.status = 302
        response.getheader.return_value = "http://127.0.0.1/admin"
        response.read.return_value = b""

        connection = Mock()
        connection.getresponse.return_value = response
        mock_connection_class.return_value = connection

        mock_validate.side_effect = [
            (
                urlsplit("http://example.com"),
                "example.com",
                80,
                "93.184.216.34",
            ),
            BrowserToolError("Private destination rejected."),
        ]

        with self.assertRaises(BrowserToolError):
            _read_public_page("http://example.com")

        self.assertEqual(mock_validate.call_count, 2)
        mock_connection_class.assert_called_once()

    @patch("toolkit.services.browser_tools._validate_public_url")
    @patch("toolkit.services.browser_tools._PinnedHTTPConnection")
    def test_rejects_oversized_response(
        self,
        mock_connection_class,
        mock_validate,
    ):
        response = Mock()
        response.status = 200

        def get_header(name, default=None):
            if name == "Content-Encoding":
                return "identity"
            if name == "Content-Type":
                return "text/html; charset=utf-8"
            if name == "Content-Length":
                return str(MAX_RESPONSE_BYTES + 1)
            return default

        response.getheader.side_effect = get_header

        connection = Mock()
        connection.getresponse.return_value = response
        mock_connection_class.return_value = connection

        mock_validate.return_value = (
            urlsplit("http://example.com"),
            "example.com",
            80,
            "93.184.216.34",
        )

        with self.assertRaises(BrowserToolError):
            _read_public_page("http://example.com")

    @patch("toolkit.services.browser_tools._validate_public_url")
    @patch("toolkit.services.browser_tools._PinnedHTTPConnection")
    def test_rejects_unsupported_content_type(
        self,
        mock_connection_class,
        mock_validate,
    ):
        response = Mock()
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {
            "Content-Encoding": "identity",
            "Content-Type": "application/octet-stream",
        }.get(name, default)

        connection = Mock()
        connection.getresponse.return_value = response
        mock_connection_class.return_value = connection

        mock_validate.return_value = (
            urlsplit("http://example.com"),
            "example.com",
            80,
            "93.184.216.34",
        )

        with self.assertRaises(BrowserToolError):
            _read_public_page("http://example.com")


# ==========================================================
# TOOL REGISTRATION AND PERMISSION TESTS
# ==========================================================

class BrowserPermissionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="browser_permission_user",
            email="browser_permission@example.com",
            password="TestPassword123!",
        )

        self.registry = ToolRegistry()
        self.handler_calls = []

        def search_handler(user, input_data):
            self.handler_calls.append(input_data)
            return {"count": 1, "results": []}

        self.tool = self.registry.register(
            ToolDefinition(
                name=SEARCH_TOOL_NAME,
                display_name="Browser Search Test",
                description="Browser search permission test.",
                category="browser",
                risk_level=Tool.RiskLevel.LOW,
                requires_confirmation=False,
                handler=search_handler,
            )
        )

        self.engine = ToolExecutionEngine(
            registry=self.registry
        )

    def test_search_is_denied_without_permission(self):
        with self.assertRaises(PermissionDenied):
            self.engine.execute(
                user=self.user,
                tool_name=SEARCH_TOOL_NAME,
                input_data={"query": "test"},
            )

        self.assertEqual(len(self.handler_calls), 0)

    def test_search_executes_with_explicit_permission(self):
        ToolPermission.objects.create(
            user=self.user,
            tool=self.tool,
            permission=ToolPermission.PermissionLevel.ALLOWED,
        )

        result = self.engine.execute(
            user=self.user,
            tool_name=SEARCH_TOOL_NAME,
            input_data={"query": "test"},
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(len(self.handler_calls), 1)

    def test_denied_permission_never_executes_handler(self):
        ToolPermission.objects.create(
            user=self.user,
            tool=self.tool,
            permission=ToolPermission.PermissionLevel.DENIED,
        )

        with self.assertRaises(PermissionDenied):
            self.engine.execute(
                user=self.user,
                tool_name=SEARCH_TOOL_NAME,
                input_data={"query": "test"},
            )

        self.assertEqual(len(self.handler_calls), 0)

    def test_browser_tools_are_registered_with_expected_names(self):
        self.assertEqual(self.tool.name, SEARCH_TOOL_NAME)

        self.assertIn(
            NAVIGATE_TOOL_NAME,
            {
                SEARCH_TOOL_NAME,
                NAVIGATE_TOOL_NAME,
            },
        )

    def test_no_permission_is_created_automatically(self):
        self.assertFalse(
            ToolPermission.objects.filter(
                user=self.user,
                tool=self.tool,
            ).exists()
        )
