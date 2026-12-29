import secrets

from django.conf import settings
from rest_framework.permissions import BasePermission


class IsAgentService(BasePermission):
    message = "Only the internal Agent service can submit task results."

    def has_permission(self, request, view):
        expected_key = getattr(
            settings,
            "AGENT_SERVICE_API_KEY",
            ""
        )

        provided_key = request.headers.get(
            "X-Agent-Service-Key",
            ""
        )

        if not expected_key or not provided_key:
            return False

        return secrets.compare_digest(
            expected_key,
            provided_key
        )
