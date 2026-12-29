
import threading

from toolkit.services.builtin_tools import register_builtin_tools
from toolkit.services.browser_tools import register_browser_tools
from toolkit.services.creative_research import register_creative_research_tool
from toolkit.services.creative_media import register_creative_image_tool
from toolkit.services.creative_documents import register_creative_document_tools
from toolkit.services.gmail_tools import register_gmail_tools


_bootstrap_lock = threading.RLock()


def initialize_builtin_tools():
    """
    Initialize all built-in tools for the current process.

    Registration is idempotent. Existing database tool records are preserved,
    and no user permissions are created automatically.
    """
    with _bootstrap_lock:
        content_tools = register_builtin_tools()
        browser_tools = register_browser_tools()
        gmail_tools = register_gmail_tools()
        creative_research_tools = register_creative_research_tool()
        creative_image_tools = register_creative_image_tool()
        creative_document_tools = register_creative_document_tools()

        return {
            "content": content_tools,
            "browser": browser_tools,
            "gmail": gmail_tools,
            "creative_studio": (
                creative_research_tools
                + creative_image_tools
                + creative_document_tools
            ),
        }
