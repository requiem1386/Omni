import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient

from accounts.models import DeviceSession
from projects.models import Project, Workspace
from sandbox.models import TerminalSession
from sandbox.services.terminal_session_service import TerminalSessionError
from sandbox.services.websocket_ticket_service import WebSocketTicketError


User = get_user_model()


class TerminalSessionAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="terminal-api-user",
            email="terminal-api@example.com",
            password="Strong-Test-Password-123!",
        )

        self.other_user = User.objects.create_user(
            username="terminal-api-other",
            email="terminal-api-other@example.com",
            password="Strong-Test-Password-123!",
        )

        self.workspace = Workspace.objects.create(user=self.user)
        self.project = Project.objects.create(
            workspace=self.workspace,
            name="Terminal API Project",
            slug="terminal-api-project",
        )

        self.device = DeviceSession.objects.create(
            user=self.user,
            device_name="API Test Device",
            device_type="desktop",
        )

        self.session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device,
            status=TerminalSession.Status.RUNNING,
            expires_at=timezone.now() + timedelta(minutes=20),
        )

        self.list_url = reverse("terminal-session-list-create")
        self.stop_url = reverse(
            "terminal-session-stop",
            kwargs={"session_id": self.session.pk},
        )
        self.ticket_url = reverse(
            "terminal-session-ticket",
            kwargs={"session_id": self.session.pk},
        )

    def authenticate(self, user=None, device=None):
        user = user or self.user
        device = device or self.device

        self.client.force_authenticate(
            user=user,
            token={"device_session_id": str(device.session_id)},
        )

    def test_list_requires_authentication(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)

    def test_list_returns_only_owned_sessions(self):
        self.authenticate()

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            str(response.data["sessions"][0]["id"]),
            str(self.session.pk),
        )
        self.assertNotIn(
            "container_name",
            response.data["sessions"][0],
        )
        self.assertNotIn(
            "workspace_id",
            response.data["sessions"][0],
        )

    @patch("sandbox.views.TerminalSessionService.create_session")
    def test_create_session_uses_device_from_access_token(self, create):
        create.return_value = self.session
        self.authenticate()

        response = self.client.post(
            self.list_url,
            {"project_id": str(self.project.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        create.assert_called_once()

        kwargs = create.call_args.kwargs
        self.assertEqual(kwargs["user"], self.user)
        self.assertEqual(kwargs["device_session"], self.device)
        self.assertEqual(kwargs["project_id"], self.project.pk)

    def test_create_rejects_missing_device_claim(self):
        self.client.force_authenticate(
            user=self.user,
            token={},
        )

        response = self.client.post(
            self.list_url,
            {"project_id": str(self.project.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    @patch("sandbox.views.TerminalSessionService.create_session")
    def test_create_maps_invalid_project_to_bad_request(self, create):
        create.side_effect = TerminalSessionError("INVALID_PROJECT_ID")
        self.authenticate()

        response = self.client.post(
            self.list_url,
            {"project_id": str(self.project.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    @patch("sandbox.views.TerminalSessionService.create_session")
    def test_create_maps_foreign_project_to_not_found(self, create):
        create.side_effect = TerminalSessionError("PROJECT_NOT_FOUND")
        self.authenticate()

        response = self.client.post(
            self.list_url,
            {"project_id": str(uuid.uuid4())},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    @patch("sandbox.views.TerminalSessionService.create_session")
    def test_create_enforces_session_limit_response(self, create):
        create.side_effect = TerminalSessionError(
            "MAX_ACTIVE_TERMINAL_SESSIONS"
        )
        self.authenticate()

        response = self.client.post(
            self.list_url,
            {"project_id": str(self.project.pk)},
            format="json",
        )

        self.assertEqual(response.status_code, 429)

    @patch("sandbox.views.TerminalSessionService.stop_session")
    def test_stop_returns_owned_session(self, stop):
        stop.return_value = self.session
        self.authenticate()

        response = self.client.post(self.stop_url)

        self.assertEqual(response.status_code, 200)
        stop.assert_called_once_with(
            user=self.user,
            session_id=self.session.pk,
        )

    @patch("sandbox.views.TerminalSessionService.stop_session")
    def test_stop_hides_foreign_session(self, stop):
        stop.side_effect = TerminalSessionError(
            "TERMINAL_SESSION_NOT_FOUND"
        )
        self.authenticate()

        response = self.client.post(
            reverse(
                "terminal-session-stop",
                kwargs={"session_id": uuid.uuid4()},
            )
        )

        self.assertEqual(response.status_code, 404)

    @patch("sandbox.views.WebSocketTicketService.issue_ticket")
    def test_ticket_returns_short_lived_ticket(self, issue):
        expires_at = timezone.now() + timedelta(seconds=30)
        issue.return_value = {
            "token": "one-time-secret-ticket",
            "expires_at": expires_at,
        }
        self.authenticate()

        response = self.client.post(self.ticket_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["ticket"],
            "one-time-secret-ticket",
        )
        self.assertEqual(response.data["expires_in"], 30)
        self.assertEqual(
            response.data["subprotocol"],
            "omniai.terminal.v1",
        )
        issue.assert_called_once_with(
            user=self.user,
            session_id=self.session.pk,
        )

    @patch("sandbox.views.WebSocketTicketService.issue_ticket")
    def test_ticket_rejects_foreign_session(self, issue):
        issue.side_effect = WebSocketTicketError(
            "TERMINAL_SESSION_NOT_FOUND"
        )
        self.authenticate()

        response = self.client.post(
            reverse(
                "terminal-session-ticket",
                kwargs={"session_id": uuid.uuid4()},
            )
        )

        self.assertEqual(response.status_code, 404)

    @patch("sandbox.views.WebSocketTicketService.issue_ticket")
    def test_ticket_rejects_non_running_session(self, issue):
        issue.side_effect = WebSocketTicketError(
            "TERMINAL_SESSION_NOT_RUNNING"
        )
        self.authenticate()

        response = self.client.post(self.ticket_url)

        self.assertEqual(response.status_code, 409)

    @patch("sandbox.views.WebSocketTicketService.issue_ticket")
    def test_ticket_maps_inactive_user_to_forbidden(self, issue):
        issue.side_effect = WebSocketTicketError(
            "USER_ACCOUNT_INACTIVE"
        )
        self.authenticate()

        response = self.client.post(self.ticket_url)

        self.assertEqual(response.status_code, 403)

    def test_ticket_requires_authentication(self):
        response = self.client.post(self.ticket_url)
        self.assertEqual(response.status_code, 401)
