import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from sandbox.models import TerminalSession, WebSocketTicket
from sandbox.services.terminal_session_service import TerminalSessionError


class WebSocketTicketError(RuntimeError):
    pass


class WebSocketTicketService:
    TTL_SECONDS = 30
    TOKEN_BYTES = 32
    MAX_TOKEN_LENGTH = 256

    @staticmethod
    def _hash_token(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def issue_ticket(self, *, user, session_id):
        if not user or not user.is_authenticated:
            raise WebSocketTicketError("AUTHENTICATION_REQUIRED")

        if not user.is_active:
            raise WebSocketTicketError("USER_ACCOUNT_INACTIVE")

        try:
            session = TerminalSession.objects.select_related(
                "device_session",
                "project__workspace",
            ).get(
                pk=session_id,
                created_by=user,
                project__workspace__user=user,
            )
        except (TerminalSession.DoesNotExist, ValueError, TypeError) as exc:
            raise WebSocketTicketError(
                "TERMINAL_SESSION_NOT_FOUND"
            ) from exc

        now = timezone.now()

        if session.status != TerminalSession.Status.RUNNING:
            raise WebSocketTicketError("TERMINAL_SESSION_NOT_RUNNING")

        if session.expires_at <= now:
            raise WebSocketTicketError("TERMINAL_SESSION_EXPIRED")

        if (
            not session.device_session.is_active
            or session.device_session.user_id != user.pk
        ):
            raise WebSocketTicketError("INVALID_DEVICE_SESSION")

        token = secrets.token_urlsafe(self.TOKEN_BYTES)
        token_hash = self._hash_token(token)

        ticket = WebSocketTicket.objects.create(
            terminal_session=session,
            token_hash=token_hash,
            expires_at=now + timedelta(seconds=self.TTL_SECONDS),
        )

        return {
            "ticket": ticket,
            "token": token,
            "expires_at": ticket.expires_at,
        }

    def consume_ticket(self, *, token):
        if (
            not isinstance(token, str)
            or not token
            or len(token) > self.MAX_TOKEN_LENGTH
        ):
            raise WebSocketTicketError("INVALID_WEBSOCKET_TICKET")

        token_hash = self._hash_token(token)
        now = timezone.now()

        with transaction.atomic():
            try:
                ticket = WebSocketTicket.objects.select_related(
                    "terminal_session__device_session",
                    "terminal_session__created_by",
                    "terminal_session__project__workspace",
                ).get(token_hash=token_hash)
            except WebSocketTicket.DoesNotExist as exc:
                raise WebSocketTicketError(
                    "INVALID_WEBSOCKET_TICKET"
                ) from exc

            if ticket.consumed_at is not None:
                raise WebSocketTicketError(
                    "WEBSOCKET_TICKET_ALREADY_USED"
                )

            if ticket.expires_at <= now:
                raise WebSocketTicketError(
                    "WEBSOCKET_TICKET_EXPIRED"
                )

            session = ticket.terminal_session

            if session.status != TerminalSession.Status.RUNNING:
                raise WebSocketTicketError(
                    "TERMINAL_SESSION_NOT_RUNNING"
                )

            if session.expires_at <= now:
                raise WebSocketTicketError(
                    "TERMINAL_SESSION_EXPIRED"
                )

            if not session.created_by.is_active:
                raise WebSocketTicketError(
                    "USER_ACCOUNT_INACTIVE"
                )

            if (
                not session.device_session.is_active
                or session.device_session.user_id != session.created_by_id
            ):
                raise WebSocketTicketError(
                    "INVALID_DEVICE_SESSION"
                )

            if session.project.workspace.user_id != session.created_by_id:
                raise WebSocketTicketError(
                    "PROJECT_ACCESS_REVOKED"
                )

            consumed = WebSocketTicket.objects.filter(
                pk=ticket.pk,
                consumed_at__isnull=True,
                expires_at__gt=now,
                terminal_session__status=TerminalSession.Status.RUNNING,
                terminal_session__expires_at__gt=now,
                terminal_session__device_session__is_active=True,
                terminal_session__created_by__is_active=True,
                terminal_session__project__workspace__user_id=(
                    session.created_by_id
                ),
            ).update(consumed_at=now)

            if consumed != 1:
                raise WebSocketTicketError(
                    "WEBSOCKET_TICKET_UNAVAILABLE"
                )

            session.last_activity = now
            TerminalSession.objects.filter(
                pk=session.pk,
                status=TerminalSession.Status.RUNNING,
                expires_at__gt=now,
                device_session__is_active=True,
                created_by__is_active=True,
            ).update(last_activity=now)

            session.last_activity = now

        return session
