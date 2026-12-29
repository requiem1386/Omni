import os

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_asgi_application = get_asgi_application()

from sandbox.routing import websocket_urlpatterns


application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": OriginValidator(
        URLRouter(websocket_urlpatterns),
        [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
    ),
})
