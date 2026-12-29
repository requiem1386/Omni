
import ipaddress
import http.client
import logging
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from ddgs import DDGS

from toolkit.models import Tool
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import (
    ToolDefinition,
    ToolNotFound,
)


logger = logging.getLogger(__name__)

SEARCH_TOOL_NAME = "browser.search"
NAVIGATE_TOOL_NAME = "browser.navigate"

SEARCH_TIMEOUT_SECONDS = 12
NAVIGATE_TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 1_000_000
MAX_REDIRECTS = 3


class BrowserToolError(Exception):
    """Raised when a browser tool cannot safely complete its operation."""


class _PageTextParser(HTMLParser):
    """Extract readable text and the document title without executing scripts."""

    BLOCK_TAGS = {
        "address", "article", "blockquote", "br", "div", "footer",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "li",
        "main", "ol", "p", "section", "table", "tr", "ul",
    }
    IGNORED_TAGS = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title_parts = []
        self.in_title = False
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in self.IGNORED_TAGS:
            self.ignored.append(tag)
            return

        if self.ignored:
            return

        if tag == "title":
            self.in_title = True

        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()

        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return

        if tag == "title":
            self.in_title = False

        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.ignored:
            return

        if self.in_title:
            self.title_parts.append(data)

        self.parts.append(data)

    def result(self):
        raw_text = "".join(self.parts)
        lines = [
            " ".join(line.split())
            for line in raw_text.splitlines()
        ]
        text = "\n".join(line for line in lines if line)

        title = " ".join(" ".join(self.title_parts).split())

        return title[:500], text


def _validate_public_url(url):
    """
    Validate a public HTTP(S) URL and resolve its host.

    Every resolved address must be globally routable. Connections are made
    directly to the validated IP, while preserving the original hostname
    for the HTTP Host header and TLS certificate verification.
    """
    if not isinstance(url, str) or not url.strip():
        raise BrowserToolError("A valid URL is required.")

    if len(url) > 2048:
        raise BrowserToolError("URL is too long.")

    try:
        parsed = urlsplit(url.strip())
        scheme = parsed.scheme.lower()

        if scheme not in {"http", "https"}:
            raise BrowserToolError("Only HTTP and HTTPS URLs are allowed.")

        if parsed.username is not None or parsed.password is not None:
            raise BrowserToolError("URLs containing credentials are not allowed.")

        hostname = parsed.hostname
        if not hostname:
            raise BrowserToolError("URL hostname is missing.")

        hostname = hostname.rstrip(".").encode("idna").decode("ascii").lower()

        if (
            hostname == "localhost"
            or hostname.endswith(".localhost")
            or hostname.endswith(".local")
            or hostname.endswith(".internal")
        ):
            raise BrowserToolError("Local and internal hosts are not allowed.")

        port = parsed.port or (443 if scheme == "https" else 80)

        if port not in {80, 443}:
            raise BrowserToolError("Only standard HTTP and HTTPS ports are allowed.")

        # A URL with an explicit port inconsistent with its scheme is rejected.
        if parsed.port is not None:
            if (scheme == "http" and port != 80) or (
                scheme == "https" and port != 443
            ):
                raise BrowserToolError("Non-standard URL ports are not allowed.")

        addresses = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )

        resolved_ips = []
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])

            if not ip.is_global:
                raise BrowserToolError(
                    "The URL resolves to a non-public IP address."
                )

            resolved_ips.append(str(ip))

        if not resolved_ips:
            raise BrowserToolError("The URL hostname could not be resolved.")

        # Reject mixed public/private DNS answers rather than selecting
        # only the public address.
        return parsed, hostname, port, resolved_ips[0]

    except BrowserToolError:
        raise
    except (ValueError, UnicodeError, socket.gaierror, OSError) as exc:
        raise BrowserToolError("The URL is invalid or cannot be resolved.") from exc


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, ip_address, timeout):
        super().__init__(host=host, port=port, timeout=timeout)
        self._validated_ip = ip_address

    def connect(self):
        self.sock = socket.create_connection(
            (self._validated_ip, self.port),
            timeout=self.timeout,
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, ip_address, timeout):
        super().__init__(
            host=host,
            port=port,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
        self._validated_ip = ip_address

    def connect(self):
        raw_socket = socket.create_connection(
            (self._validated_ip, self.port),
            timeout=self.timeout,
        )
        try:
            self.sock = self._context.wrap_socket(
                raw_socket,
                server_hostname=self.host,
            )
        except Exception:
            raw_socket.close()
            raise


def _read_public_page(url):
    """Fetch a public page with pinned DNS, bounded redirects and response size."""
    current_url = url

    for redirect_number in range(MAX_REDIRECTS + 1):
        parsed, hostname, port, ip_address = _validate_public_url(current_url)

        # HTTP request targets must be ASCII. Encode Unicode path/query
        # characters while preserving existing percent-escapes and URL syntax.
        path = quote(
            parsed.path or "/",
            safe="/%:@!$&'()*+,;=-._~",
        )
        if parsed.query:
            path += "?" + quote(
                parsed.query,
                safe="/%?:@!$&'()*+,;=-._~",
            )

        if parsed.scheme.lower() == "https":
            connection = _PinnedHTTPSConnection(
                hostname,
                port,
                ip_address,
                NAVIGATE_TIMEOUT_SECONDS,
            )
        else:
            connection = _PinnedHTTPConnection(
                hostname,
                port,
                ip_address,
                NAVIGATE_TIMEOUT_SECONDS,
            )

        try:
            connection.request(
                "GET",
                path,
                headers={
                    "User-Agent": "OmniAI-Browser/1.0",
                    "Accept": "text/html,text/plain,application/xhtml+xml",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )

            response = connection.getresponse()

            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                response.read(4096)

                if not location:
                    raise BrowserToolError("The redirect did not include a destination.")

                if redirect_number >= MAX_REDIRECTS:
                    raise BrowserToolError("The page exceeded the redirect limit.")

                current_url = urljoin(current_url, location)
                continue

            if response.status < 200 or response.status >= 300:
                raise BrowserToolError(
                    f"The website returned HTTP status {response.status}."
                )

            content_encoding = (
                response.getheader("Content-Encoding", "identity").strip().lower()
            )
            if content_encoding not in {"", "identity"}:
                raise BrowserToolError("Compressed page responses are not supported.")

            content_type = response.getheader("Content-Type", "").lower()
            if not (
                content_type.startswith("text/html")
                or content_type.startswith("text/plain")
                or content_type.startswith("application/xhtml+xml")
            ):
                raise BrowserToolError("The URL did not return an HTML or text page.")

            declared_length = response.getheader("Content-Length")
            if declared_length:
                try:
                    if int(declared_length) > MAX_RESPONSE_BYTES:
                        raise BrowserToolError("The page is too large to process.")
                except ValueError:
                    raise BrowserToolError("The server returned an invalid content length.")

            chunks = []
            total = 0

            while True:
                chunk = response.read(min(65536, MAX_RESPONSE_BYTES + 1 - total))
                if not chunk:
                    break

                chunks.append(chunk)
                total += len(chunk)

                if total > MAX_RESPONSE_BYTES:
                    raise BrowserToolError("The page exceeded the maximum response size.")

            body = b"".join(chunks)

            charset = "utf-8"
            for part in content_type.split(";")[1:]:
                key, separator, value = part.strip().partition("=")
                if separator and key.strip() == "charset":
                    charset = value.strip().strip('"\'')[:40]
                    break

            try:
                decoded = body.decode(charset, errors="replace")
            except LookupError:
                decoded = body.decode("utf-8", errors="replace")

            if content_type.startswith("text/plain"):
                return current_url, "", decoded[:20000]

            parser = _PageTextParser()
            parser.feed(decoded)
            parser.close()
            title, text = parser.result()

            return current_url, title, text[:20000]

        except BrowserToolError:
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException, TimeoutError) as exc:
            raise BrowserToolError("The webpage could not be retrieved safely.") from exc
        finally:
            connection.close()

    raise BrowserToolError("The redirect limit was exceeded.")


def _browser_search_handler(*, user, input_data):
    query = input_data.get("query")
    if not isinstance(query, str) or not query.strip():
        raise BrowserToolError("A search query is required.")

    query = query.strip()
    if len(query) > 500:
        raise BrowserToolError("Search query is too long.")

    max_results = input_data.get("max_results", 5)
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= 10
    ):
        raise BrowserToolError("max_results must be an integer between 1 and 10.")

    try:
        search_client = DDGS(timeout=SEARCH_TIMEOUT_SECONDS)
        raw_results = search_client.text(
            query,
            max_results=max_results,
        )

        results = []
        for item in raw_results or []:
            if not isinstance(item, dict):
                continue

            title = item.get("title")
            url = item.get("href") or item.get("url")
            snippet = item.get("body") or item.get("snippet") or ""

            if not isinstance(title, str) or not isinstance(url, str):
                continue

            parsed = urlsplit(url)
            if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                continue

            results.append({
                "title": title[:500],
                "url": url[:2048],
                "snippet": str(snippet)[:1500],
            })

            if len(results) >= max_results:
                break

        return {
            "query": query,
            "count": len(results),
            "results": results,
        }

    except BrowserToolError:
        raise
    except Exception as exc:
        logger.warning(
            "Browser search provider failed. ErrorType=%s",
            type(exc).__name__,
        )
        raise BrowserToolError("Web search is temporarily unavailable.") from exc


def _browser_navigate_handler(*, user, input_data):
    url = input_data.get("url")
    max_chars = input_data.get("max_chars", 8000)

    if (
        isinstance(max_chars, bool)
        or not isinstance(max_chars, int)
        or not 500 <= max_chars <= 12000
    ):
        raise BrowserToolError("max_chars must be between 500 and 12000.")

    final_url, title, page_text = _read_public_page(url)

    if not page_text.strip():
        raise BrowserToolError("No readable text was found on the webpage.")

    return {
        "url": final_url,
        "title": title,
        "content": page_text[:max_chars],
        "characters": min(len(page_text), max_chars),
    }


def register_browser_tools():
    """Register browser tools without silently granting user permissions."""
    definitions = (
        ToolDefinition(
            name=SEARCH_TOOL_NAME,
            display_name="Browser Web Search",
            description="Search public web sources and return titles, URLs and snippets.",
            category="browser",
            risk_level=Tool.RiskLevel.LOW,
            requires_confirmation=False,
            handler=_browser_search_handler,
        ),
        ToolDefinition(
            name=NAVIGATE_TOOL_NAME,
            display_name="Browser Navigate",
            description="Read text from a public HTTP or HTTPS webpage.",
            category="browser",
            risk_level=Tool.RiskLevel.MEDIUM,
            requires_confirmation=False,
            handler=_browser_navigate_handler,
        ),
    )

    registered = []

    for definition in definitions:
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

        registered.append(definition.name)

    return registered
