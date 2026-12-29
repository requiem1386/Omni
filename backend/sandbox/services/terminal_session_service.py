import logging
import subprocess
import tempfile
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import close_old_connections, transaction
from django.utils import timezone

from projects.models import Project
from sandbox.models import TerminalSession
from sandbox.services.project_workspace_sync import ProjectWorkspaceSync
from sandbox.services.terminal_process import (
    TerminalProcessError,
    terminal_manager,
)
from sandbox.services.workspace_service import SandboxWorkspaceService


logger = logging.getLogger(__name__)


class TerminalSessionError(RuntimeError):
    pass


class TerminalSessionService:
    MAX_ACTIVE_SESSIONS_PER_USER = 3

    DEFAULT_IMAGE = "omniai-python:3.14"
    ALLOWED_IMAGES = {
        "omniai-python:3.14",
    }

    MEMORY_LIMIT_MB = 512
    CPU_LIMIT = 1.0
    PIDS_LIMIT = 64
    TIMEOUT_SECONDS = 1800

    def __init__(self, *, process_manager=None, workspace_service=None):
        self.process_manager = process_manager or terminal_manager
        self.workspace_service = (
            workspace_service or SandboxWorkspaceService()
        )

    def create_session(self, *, user, device_session, project_id, on_event=None):
        if not user or not user.is_authenticated:
            raise TerminalSessionError("AUTHENTICATION_REQUIRED")

        if not user.is_active:
            raise TerminalSessionError("USER_ACCOUNT_INACTIVE")

        if (
            device_session is None
            or not device_session.is_active
            or device_session.user_id != user.pk
        ):
            raise TerminalSessionError("INVALID_DEVICE_SESSION")

        try:
            project_uuid = uuid.UUID(str(project_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise TerminalSessionError("INVALID_PROJECT_ID") from exc

        try:
            project = Project.objects.select_related("workspace").get(
                pk=project_uuid,
                workspace__user=user,
            )
        except Project.DoesNotExist as exc:
            raise TerminalSessionError("PROJECT_NOT_FOUND") from exc

        active_statuses = [
            TerminalSession.Status.STARTING,
            TerminalSession.Status.RUNNING,
        ]

        with transaction.atomic():
            locked_user = get_user_model().objects.select_for_update().get(
                pk=user.pk
            )

            active_count = TerminalSession.objects.filter(
                created_by=locked_user,
                status__in=active_statuses,
                expires_at__gt=timezone.now(),
            ).count()

            if active_count >= self.MAX_ACTIVE_SESSIONS_PER_USER:
                raise TerminalSessionError("MAX_ACTIVE_TERMINAL_SESSIONS")

            session = TerminalSession.objects.create(
                project=project,
                created_by=locked_user,
                device_session=device_session,
                image=self.DEFAULT_IMAGE,
                status=TerminalSession.Status.STARTING,
                memory_limit_mb=self.MEMORY_LIMIT_MB,
                cpu_limit=self.CPU_LIMIT,
                pids_limit=self.PIDS_LIMIT,
                timeout_seconds=self.TIMEOUT_SECONDS,
                expires_at=timezone.now() + timedelta(
                    seconds=self.TIMEOUT_SECONDS
                ),
            )

        workspace_created = False

        def handle_event(event):
            event_type = event.get("type")

            if event_type in {"exit", "error"}:
                close_old_connections()

                try:
                    current = TerminalSession.objects.filter(
                        pk=session.pk,
                    ).first()

                    if current is not None:
                        now = timezone.now()

                        if event_type == "error":
                            current.status = TerminalSession.Status.FAILED
                            current.error_code = str(
                                event.get("code", "BRIDGE_ERROR")
                            )[:100]

                        elif event.get("timed_out") is True:
                            current.status = TerminalSession.Status.TIMED_OUT

                        else:
                            current.status = TerminalSession.Status.CLOSED

                        if event_type == "exit":
                            current.exit_code = event.get("code")

                        current.closed_at = now
                        current.save(update_fields=[
                            "status",
                            "error_code",
                            "exit_code",
                            "closed_at",
                            "updated_at",
                        ])

                except Exception:
                    logger.exception(
                        "Could not update terminal session lifecycle: %s",
                        session.pk,
                    )
                finally:
                    close_old_connections()

            if on_event is not None:
                on_event(event)

        container_name = f"omniai-terminal-{session.pk.hex}"

        try:
            self.workspace_service.create_workspace(session.workspace_id)
            workspace_created = True

            snapshot = ProjectWorkspaceSync().create_snapshot(
                session.project,
                snapshot_id=session.workspace_id.hex,
            )

            wsl_source = subprocess.run(
                [
                    "wsl", "-d", "Debian13", "-u", "root", "--",
                    "wslpath", "-a", snapshot["snapshot_path"].replace("\\", "/"),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=30,
            ).stdout.strip()

            workspace_path = (
                f"/opt/omniai-sandbox/jobs/{session.workspace_id}"
            )

            subprocess.run(
                [
                    "wsl", "-d", "Debian13", "-u", "root", "--",
                    "cp", "-a", f"{wsl_source}/.", workspace_path,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )

            subprocess.run(
                [
                    "wsl", "-d", "Debian13", "-u", "root", "--",
                    "chown", "-R", "65532:65532", workspace_path,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )

            terminal = self.process_manager.start(
                session_id=session.pk,
                workspace_id=session.workspace_id,
                container_name=container_name,
                image=session.image,
                memory_limit_mb=session.memory_limit_mb,
                cpu_limit=session.cpu_limit,
                pids_limit=session.pids_limit,
                timeout_seconds=session.timeout_seconds,
                on_event=handle_event,
            )

            session.container_name = container_name

            if terminal.is_alive and terminal.is_ready:
                session.status = TerminalSession.Status.RUNNING
                session.started_at = timezone.now()
            else:
                session.refresh_from_db()

                if session.status == TerminalSession.Status.STARTING:
                    raise TerminalProcessError(
                        "Terminal exited before becoming ready."
                    )

            session.save(update_fields=[
                "container_name",
                "status",
                "started_at",
                "updated_at",
            ])

            return session

        except Exception as exc:
            logger.exception(
                "Terminal session creation failed: %s",
                session.pk,
            )

            try:
                self.process_manager.stop(session.pk)
            except Exception:
                logger.exception("Terminal process cleanup failed.")

            if workspace_created:
                try:
                    self.workspace_service.delete_workspace(
                        session.workspace_id
                    )
                except Exception:
                    logger.exception("Terminal workspace cleanup failed.")

            session.status = TerminalSession.Status.FAILED
            session.closed_at = timezone.now()
            session.error_code = (
                exc.__class__.__name__[:100]
            )
            session.error_message = str(exc)[:2000]
            session.save(update_fields=[
                "status",
                "closed_at",
                "error_code",
                "error_message",
                "updated_at",
            ])

            if isinstance(exc, TerminalSessionError):
                raise

            raise TerminalSessionError(
                "TERMINAL_SESSION_CREATION_FAILED"
            ) from exc

    def get_owned_session(self, *, user, session_id):
        try:
            session_uuid = uuid.UUID(str(session_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise TerminalSessionError("INVALID_SESSION_ID") from exc

        try:
            return TerminalSession.objects.select_related(
                "project",
                "device_session",
            ).get(
                pk=session_uuid,
                created_by=user,
                project__workspace__user=user,
            )
        except TerminalSession.DoesNotExist as exc:
            raise TerminalSessionError("TERMINAL_SESSION_NOT_FOUND") from exc

    def stop_session(self, *, user, session_id):
        session = self.get_owned_session(
            user=user,
            session_id=session_id,
        )

        if session.status in {
            TerminalSession.Status.CLOSED,
            TerminalSession.Status.FAILED,
            TerminalSession.Status.TIMED_OUT,
        }:
            return session

        try:
            self.process_manager.stop(session.pk)
        except Exception:
            logger.exception(
                "Could not stop terminal process: %s",
                session.pk,
            )

        session.refresh_from_db()

        sync_error = None

        if session.status in {
            TerminalSession.Status.STARTING,
            TerminalSession.Status.RUNNING,
        }:
            try:
                with tempfile.TemporaryDirectory(
                    prefix="omniai-terminal-sync-"
                ) as temporary_directory:
                    wsl_destination = subprocess.run(
                        [
                            "wsl", "-d", "Debian13", "-u", "root", "--",
                            "wslpath", "-a", temporary_directory.replace("\\", "/"),
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    ).stdout.strip()

                    workspace_path = (
                        f"/opt/omniai-sandbox/jobs/{session.workspace_id}"
                    )

                    subprocess.run(
                        [
                            "wsl", "-d", "Debian13", "-u", "root", "--",
                            "cp", "-a", f"{workspace_path}/.",
                            wsl_destination,
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )

                    ProjectWorkspaceSync().apply_snapshot_changes(
                        project=session.project,
                        snapshot_id=session.workspace_id.hex,
                        modified_workspace=temporary_directory,
                        allow_deletions=False,
                    )

            except Exception as exc:
                sync_error = exc
                logger.exception(
                    "Terminal project sync failed for session: %s",
                    session.pk,
                )

            session.status = TerminalSession.Status.CLOSED
            session.closed_at = timezone.now()
            session.save(update_fields=[
                "status",
                "closed_at",
                "updated_at",
            ])

        if sync_error is not None:
            raise TerminalSessionError(
                "TERMINAL_PROJECT_SYNC_FAILED"
            ) from sync_error

        return session

    def touch_session(self, *, session):
        now = timezone.now()

        if session.status != TerminalSession.Status.RUNNING:
            raise TerminalSessionError("TERMINAL_SESSION_NOT_RUNNING")

        if session.expires_at <= now:
            raise TerminalSessionError("TERMINAL_SESSION_EXPIRED")

        updated = TerminalSession.objects.filter(
            pk=session.pk,
            status=TerminalSession.Status.RUNNING,
            expires_at__gt=now,
            device_session__is_active=True,
            created_by__is_active=True,
        ).update(last_activity=now)

        if not updated:
            raise TerminalSessionError("TERMINAL_SESSION_NOT_ACTIVE")

        session.last_activity = now
        return session

