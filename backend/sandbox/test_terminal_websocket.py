import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import DeviceSession
from config.asgi import application
from projects.models import Project, Workspace
from sandbox.models import TerminalSession, WebSocketTicket
from sandbox.services.websocket_ticket_service import WebSocketTicketService


User = get_user_model()


class TerminalWebSocketConsumerTests(TransactionTestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="ws-terminal-user",
            email="ws-terminal@example.com",
            password="Strong-Test-Password-123!",
        )

        self.workspace = Workspace.objects.create(user=self.user)

        self.project = Project.objects.create(
            workspace=self.workspace,
            name="WebSocket Test Project",
            slug=f"ws-test-{uuid.uuid4().hex[:8]}",
        )

        self.device = DeviceSession.objects.create(
            user=self.user,
            device_name="WebSocket Test Device",
            device_type="desktop",
        )

        self.session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device,
            status=TerminalSession.Status.RUNNING,
            expires_at=timezone.now() + timedelta(minutes=20),
        )

    def _issue_ticket(self):
        return WebSocketTicketService().issue_ticket(
            user=self.user,
            session_id=self.session.pk,
        )

    def _communicator(self, session_id, token):
        return WebsocketCommunicator(
            application,
            f"/ws/sandbox/terminal/{session_id}/",
            headers=[
                (b"origin", b"http://localhost:3000"),
            ],
            subprotocols=[
                "omniai.terminal.v1",
                f"omniai.ticket.{token}",
            ],
        )

    def test_invalid_ticket_is_rejected(self):
        async def run():
            communicator = self._communicator(
                self.session.pk,
                "invalid-ticket",
            )
            connected, close_code = await communicator.connect()

            self.assertFalse(connected)
            self.assertEqual(close_code, 4401)

        async_to_sync(run)()

    def test_ticket_for_different_route_session_is_rejected(self):
        result = self._issue_ticket()
        different_session_id = uuid.uuid4()

        async def run():
            communicator = self._communicator(
                different_session_id,
                result["token"],
            )
            connected, close_code = await communicator.connect()

            self.assertFalse(connected)
            self.assertEqual(close_code, 4403)

        async_to_sync(run)()

        ticket = WebSocketTicket.objects.get(pk=result["ticket"].pk)
        self.assertIsNotNone(ticket.consumed_at)

    def test_valid_connection_input_resize_output_and_cleanup(self):
        result = self._issue_ticket()

        terminal = MagicMock()
        terminal.is_ready = True

        callbacks = []

        terminal.subscribe.side_effect = lambda callback: callbacks.append(
            callback
        )

        async def run():
            communicator = self._communicator(
                self.session.pk,
                result["token"],
            )

            connected, subprotocol = await communicator.connect()

            self.assertTrue(connected)
            self.assertEqual(subprotocol, "omniai.terminal.v1")

            ready = await communicator.receive_json_from(timeout=3)

            self.assertEqual(ready["type"], "ready")
            self.assertEqual(ready["session_id"], str(self.session.pk))
            self.assertEqual(ready["cols"], 80)
            self.assertEqual(ready["rows"], 24)

            await communicator.send_json_to({
                "type": "input",
                "data": "whoami\n",
            })

            await communicator.send_json_to({
                "type": "resize",
                "cols": 100,
                "rows": 30,
            })

            self.assertEqual(len(callbacks), 1)

            callbacks[0]({
                "type": "output",
                "data": "SGVsbG8=",
            })

            output = await communicator.receive_json_from(timeout=3)

            self.assertEqual(output["type"], "output")
            self.assertEqual(output["encoding"], "base64")
            self.assertEqual(output["data"], "SGVsbG8=")

            await communicator.disconnect()

        with (
            patch(
                "sandbox.consumers.terminal.terminal_manager.get",
                return_value=terminal,
            ),
            patch(
                "sandbox.consumers.terminal.terminal_manager.stop",
            ) as stop_terminal,
        ):
            async_to_sync(run)()

        terminal.send_input.assert_called_once_with("whoami\n")
        terminal.resize.assert_called_once_with(cols=100, rows=30)
        terminal.subscribe.assert_called_once()
        terminal.unsubscribe.assert_called_once()
        stop_terminal.assert_called_once_with(str(self.session.pk))

        self.session.refresh_from_db()

        self.assertEqual(
            self.session.status,
            TerminalSession.Status.CLOSED,
        )
        self.assertIsNotNone(self.session.closed_at)
