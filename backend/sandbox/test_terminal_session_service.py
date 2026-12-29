import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import DeviceSession
from projects.models import Project, Workspace
from sandbox.models import TerminalSession
from sandbox.services.terminal_session_service import (
    TerminalSessionError,
    TerminalSessionService,
)


User = get_user_model()


class TerminalSessionServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="terminal-user",
            email="terminal@example.com",
            password="Strong-Test-Password-123!",
        )

        self.other_user = User.objects.create_user(
            username="other-user",
            email="other@example.com",
            password="Strong-Test-Password-123!",
        )

        self.workspace = Workspace.objects.create(user=self.user)

        self.project = Project.objects.create(
            workspace=self.workspace,
            name="Terminal Test Project",
            slug="terminal-test-project",
        )

        self.device_session = DeviceSession.objects.create(
            user=self.user,
            device_name="Test Device",
            device_type="desktop",
        )

        self.process_manager = MagicMock()
        self.workspace_service = MagicMock()

        terminal = MagicMock()
        terminal.is_alive = True
        terminal.is_ready = True

        self.process_manager.start.return_value = terminal

        self.service = TerminalSessionService(
            process_manager=self.process_manager,
            workspace_service=self.workspace_service,
        )

    def test_create_session_success(self):
        session = self.service.create_session(
            user=self.user,
            device_session=self.device_session,
            project_id=self.project.pk,
        )

        self.assertEqual(
            session.status,
            TerminalSession.Status.RUNNING,
        )
        self.assertEqual(session.created_by, self.user)
        self.assertEqual(session.project, self.project)
        self.assertEqual(session.device_session, self.device_session)

        self.assertEqual(
            session.container_name,
            f"omniai-terminal-{session.pk.hex}",
        )

        self.assertEqual(session.image, "omniai-python:3.14")
        self.assertEqual(session.memory_limit_mb, 512)
        self.assertEqual(session.pids_limit, 64)

        self.workspace_service.create_workspace.assert_called_once_with(
            session.workspace_id
        )

        self.process_manager.start.assert_called_once()

    def test_rejects_inactive_device_session(self):
        self.device_session.is_active = False
        self.device_session.save(update_fields=["is_active"])

        with self.assertRaises(TerminalSessionError):
            self.service.create_session(
                user=self.user,
                device_session=self.device_session,
                project_id=self.project.pk,
            )

        self.workspace_service.create_workspace.assert_not_called()
        self.process_manager.start.assert_not_called()

    def test_rejects_device_session_owned_by_another_user(self):
        with self.assertRaises(TerminalSessionError):
            self.service.create_session(
                user=self.other_user,
                device_session=self.device_session,
                project_id=self.project.pk,
            )

        self.workspace_service.create_workspace.assert_not_called()

    def test_rejects_project_owned_by_another_user(self):
        other_workspace = Workspace.objects.create(
            user=self.other_user,
        )

        other_project = Project.objects.create(
            workspace=other_workspace,
            name="Private Project",
            slug="private-project",
        )

        with self.assertRaises(TerminalSessionError):
            self.service.create_session(
                user=self.user,
                device_session=self.device_session,
                project_id=other_project.pk,
            )

        self.workspace_service.create_workspace.assert_not_called()

    def test_rejects_invalid_project_id(self):
        with self.assertRaises(TerminalSessionError):
            self.service.create_session(
                user=self.user,
                device_session=self.device_session,
                project_id="invalid-project-id",
            )

        self.process_manager.start.assert_not_called()

    def test_enforces_maximum_active_sessions(self):
        for index in range(3):
            TerminalSession.objects.create(
                project=self.project,
                created_by=self.user,
                device_session=self.device_session,
                expires_at=timezone.now() + timedelta(minutes=20),
                status=TerminalSession.Status.RUNNING,
            )

        with self.assertRaises(TerminalSessionError) as context:
            self.service.create_session(
                user=self.user,
                device_session=self.device_session,
                project_id=self.project.pk,
            )

        self.assertEqual(
            str(context.exception),
            "MAX_ACTIVE_TERMINAL_SESSIONS",
        )

        self.workspace_service.create_workspace.assert_not_called()
        self.process_manager.start.assert_not_called()

    def test_cleans_workspace_when_process_start_fails(self):
        self.process_manager.start.side_effect = RuntimeError(
            "Docker bridge failed"
        )

        with self.assertRaises(TerminalSessionError):
            self.service.create_session(
                user=self.user,
                device_session=self.device_session,
                project_id=self.project.pk,
            )

        session = TerminalSession.objects.latest("created_at")

        self.assertEqual(
            session.status,
            TerminalSession.Status.FAILED,
        )

        self.assertTrue(session.closed_at is not None)

        self.workspace_service.create_workspace.assert_called_once_with(
            session.workspace_id
        )

        self.workspace_service.delete_workspace.assert_called_once_with(
            session.workspace_id
        )

        self.process_manager.stop.assert_called_once_with(session.pk)

    def test_get_owned_session_rejects_other_user(self):
        session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device_session,
            expires_at=timezone.now() + timedelta(minutes=20),
        )

        with self.assertRaises(TerminalSessionError):
            self.service.get_owned_session(
                user=self.other_user,
                session_id=session.pk,
            )

    @patch("sandbox.services.terminal_session_service.ProjectWorkspaceSync")
    @patch("sandbox.services.terminal_session_service.subprocess.run")
    def test_stop_session_closes_running_session(
        self,
        mock_subprocess_run,
        mock_sync_class,
    ):
        session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device_session,
            status=TerminalSession.Status.RUNNING,
            expires_at=timezone.now() + timedelta(minutes=20),
        )

        first_result = MagicMock()
        first_result.stdout = "/tmp/omniai-terminal-sync-test\\n"
        mock_subprocess_run.return_value = first_result

        result = self.service.stop_session(
            user=self.user,
            session_id=session.pk,
        )

        self.assertEqual(result.status, TerminalSession.Status.CLOSED)
        self.assertIsNotNone(result.closed_at)

        self.process_manager.stop.assert_called_once_with(session.pk)
        self.assertEqual(mock_subprocess_run.call_count, 2)

        mock_sync_class.return_value.apply_snapshot_changes.assert_called_once()

    def test_touch_rejects_expired_session(self):
        session = TerminalSession.objects.create(
            project=self.project,
            created_by=self.user,
            device_session=self.device_session,
            status=TerminalSession.Status.RUNNING,
            expires_at=timezone.now() - timedelta(seconds=1),
        )

        with self.assertRaises(TerminalSessionError):
            self.service.touch_session(session=session)


class TerminalSessionServiceSecurityTests(TestCase):

    def test_inactive_user_cannot_create_session(self):
        user = User.objects.create_user(
            username="inactive-user",
            email="inactive@example.com",
            password="Strong-Test-Password-123!",
            is_active=False,
        )

        workspace = Workspace.objects.create(user=user)

        project = Project.objects.create(
            workspace=workspace,
            name="Inactive Project",
            slug="inactive-project",
        )

        device = DeviceSession.objects.create(
            user=user,
            device_name="Device",
            is_active=True,
        )

        manager = MagicMock()
        workspace_service = MagicMock()

        service = TerminalSessionService(
            process_manager=manager,
            workspace_service=workspace_service,
        )

        with self.assertRaises(TerminalSessionError):
            service.create_session(
                user=user,
                device_session=device,
                project_id=project.pk,
            )

        workspace_service.create_workspace.assert_not_called()
