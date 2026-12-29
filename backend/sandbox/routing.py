from django.urls import re_path

from sandbox.consumers.terminal import TerminalConsumer


websocket_urlpatterns = [
    re_path(
        r"^ws/sandbox/terminal/(?P<session_id>[0-9a-f-]{36})/$",
        TerminalConsumer.as_asgi(),
    ),
]
