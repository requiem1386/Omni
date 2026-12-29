import hashlib
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import DeviceSession
from projects.models import Project, Workspace
from sandbox.models import TerminalSession, WebSocketTicket
from sandbox.services.websocket_ticket_service import (
    WebSocketTicketError,
    WebSocketTicketService,
)


User = get_user_model()


class WebSocketTicketServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="ticket-user",
            email="ticket@example.com",
            password="Strong-Test-Password-123!",
        )

        self.other_user = User.objects.create_user(
            username="ticket-other",
            email="ticket-other@example.com",
            password="Strong-Test-Password-123!",
        )

        self.workspace = Workspace.objects.create(user=self.user)

        self.project = Project.objects.create(
            workspace=self.workspace,
            name="Ticket Test Project",
            slug="ticket-test-project",
        )

        self.device = DeviceSession.objects.create(
            user=self.user,
            device_name="Ticket Test Device",
            device_type="desktop",
        )

        self.session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device,
            status=TerminalSession.Status.RUNNING,
            expires_at=timezone.now() + timedelta(minutes=20),
        )

        self.service = WebSocketTicketService()

    def issue(self):
        return self.service.issue_ticket(
            user=self.user,
            session_id=self.session.pk,
        )

    def test_issue_ticket_stores_only_token_hash(self):
        result = self.issue()

        self.assertTrue(result["token"])
        self.assertEqual(len(result["token"]), 43)
        self.assertEqual(
            result["ticket"].token_hash,
            hashlib.sha256(
                result["token"].encode("utf-8")
            ).hexdigest(),
        )
        self.assertNotEqual(
            result["ticket"].token_hash,
            result["token"],
        )
        self.assertGreater(result["expires_at"], timezone.now())

    def test_issue_ticket_rejects_other_users_session(self):
        with self.assertRaises(WebSocketTicketError) as context:
            self.service.issue_ticket(
                user=self.other_user,
                session_id=self.session.pk,
            )

        self.assertEqual(
            str(context.exception),
            "TERMINAL_SESSION_NOT_FOUND",
        )

    def test_issue_ticket_rejects_inactive_user(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        with self.assertRaises(WebSocketTicketError) as context:
            self.issue()

        self.assertEqual(
            str(context.exception),
            "USER_ACCOUNT_INACTIVE",
        )

    def test_issue_ticket_rejects_inactive_device(self):
        self.device.is_active = False
        self.device.save(update_fields=["is_active"])

        with self.assertRaises(WebSocketTicketError) as context:
            self.issue()

        self.assertEqual(
            str(context.exception),
            "INVALID_DEVICE_SESSION",
        )

    def test_issue_ticket_rejects_non_running_session(self):
        self.session.status = TerminalSession.Status.CLOSED
        self.session.save(update_fields=["status"])

        with self.assertRaises(WebSocketTicketError) as context:
            self.issue()

        self.assertEqual(
            str(context.exception),
            "TERMINAL_SESSION_NOT_RUNNING",
        )

    def test_issue_ticket_rejects_expired_session(self):
        self.session.expires_at = timezone.now() - timedelta(seconds=1)
        self.session.save(update_fields=["expires_at"])

        with self.assertRaises(WebSocketTicketError) as context:
            self.issue()

        self.assertEqual(
            str(context.exception),
            "TERMINAL_SESSION_EXPIRED",
        )

    def test_consume_ticket_success(self):
        result = self.issue()

        session = self.service.consume_ticket(token=result["token"])

        self.assertEqual(session.pk, self.session.pk)

        ticket = WebSocketTicket.objects.get(pk=result["ticket"].pk)
        self.assertIsNotNone(ticket.consumed_at)

    def test_ticket_cannot_be_consumed_twice(self):
        result = self.issue()

        self.service.consume_ticket(token=result["token"])

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "WEBSOCKET_TICKET_ALREADY_USED",
        )

    def test_consume_rejects_invalid_token(self):
        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token="invalid-token")

        self.assertEqual(
            str(context.exception),
            "INVALID_WEBSOCKET_TICKET",
        )

    def test_consume_rejects_expired_ticket(self):
        result = self.issue()

        WebSocketTicket.objects.filter(
            pk=result["ticket"].pk
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "WEBSOCKET_TICKET_EXPIRED",
        )

    def test_consume_rejects_closed_terminal_session(self):
        result = self.issue()

        TerminalSession.objects.filter(
            pk=self.session.pk
        ).update(status=TerminalSession.Status.CLOSED)

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "TERMINAL_SESSION_NOT_RUNNING",
        )

    def test_consume_rejects_inactive_device(self):
        result = self.issue()

        DeviceSession.objects.filter(
            pk=self.device.pk
        ).update(is_active=False)

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "INVALID_DEVICE_SESSION",
        )

    def test_consume_rejects_inactive_user(self):
        result = self.issue()

        User.objects.filter(pk=self.user.pk).update(is_active=False)

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "USER_ACCOUNT_INACTIVE",
        )

    def test_consume_rejects_revoked_project_access(self):
        result = self.issue()

        other_workspace = Workspace.objects.create(
            user=self.other_user,
        )

        Project.objects.filter(pk=self.project.pk).update(
            workspace=other_workspace,
        )

        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(token=result["token"])

        self.assertEqual(
            str(context.exception),
            "PROJECT_ACCESS_REVOKED",
        )

    def test_consume_rejects_non_string_token(self):
        for invalid_token in (None, 123, b"token", ""):
            with self.subTest(token=invalid_token):
                with self.assertRaises(WebSocketTicketError):
                    self.service.consume_ticket(token=invalid_token)

    def test_consume_rejects_oversized_token(self):
        with self.assertRaises(WebSocketTicketError) as context:
            self.service.consume_ticket(
                token="x" * (self.service.MAX_TOKEN_LENGTH + 1)
            )

        self.assertEqual(
            str(context.exception),
            "INVALID_WEBSOCKET_TICKET",
        )
