import base64
import io
import json
import uuid
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from sandbox.services.terminal_process import (
    DockerTerminalManager,
    DockerTerminalProcess,
    TerminalProcessError,
)


class TerminalProcessValidationTests(SimpleTestCase):

    def setUp(self):
        self.session_id = uuid.uuid4()
        self.workspace_id = uuid.uuid4()
        self.container_name = (
            f"omniai-terminal-{self.session_id.hex}"
        )

    def make_terminal(self):
        terminal = DockerTerminalProcess(
            session_id=self.session_id,
            workspace_id=self.workspace_id,
            container_name=self.container_name,
        )

        terminal.process = MagicMock()
        terminal.process.poll.return_value = None
        terminal.process.stdin = io.BytesIO()

        return terminal

    def test_rejects_invalid_container_name(self):
        with self.assertRaises(ValueError):
            DockerTerminalProcess(
                session_id=self.session_id,
                workspace_id=self.workspace_id,
                container_name="invalid-container",
            )

    def test_rejects_invalid_session_uuid(self):
        with self.assertRaises(ValueError):
            DockerTerminalProcess(
                session_id="not-a-uuid",
                workspace_id=self.workspace_id,
                container_name="invalid",
            )

    def test_sends_input_as_base64_json(self):
        terminal = self.make_terminal()
        terminal.send_input("hello\n")

        terminal.process.stdin.seek(0)
        event = json.loads(terminal.process.stdin.read().decode())

        self.assertEqual(event["type"], "input")
        self.assertEqual(
            base64.b64decode(event["data"]),
            b"hello\n",
        )

    def test_rejects_input_over_64_kib(self):
        terminal = self.make_terminal()

        with self.assertRaises(ValueError):
            terminal.send_input(b"x" * 65537)

    def test_rejects_invalid_input_type(self):
        terminal = self.make_terminal()

        with self.assertRaises(ValueError):
            terminal.send_input(123)

    def test_accepts_valid_terminal_resize(self):
        terminal = self.make_terminal()
        terminal.resize(cols=120, rows=40)

        terminal.process.stdin.seek(0)
        event = json.loads(terminal.process.stdin.read().decode())

        self.assertEqual(event["type"], "resize")
        self.assertEqual(event["cols"], 120)
        self.assertEqual(event["rows"], 40)

    def test_rejects_invalid_terminal_resize(self):
        terminal = self.make_terminal()

        invalid_dimensions = [
            (0, 40),
            (301, 40),
            (80, 0),
            (80, 151),
            (True, 40),
            (80, "40"),
        ]

        for cols, rows in invalid_dimensions:
            with self.subTest(cols=cols, rows=rows):
                with self.assertRaises(ValueError):
                    terminal.resize(cols=cols, rows=rows)


class TerminalManagerTests(SimpleTestCase):

    def test_rejects_duplicate_session(self):
        manager = DockerTerminalManager()
        session_id = uuid.uuid4()

        with patch(
            "sandbox.services.terminal_process.DockerTerminalProcess"
        ) as process_class:
            fake_terminal = process_class.return_value
            fake_terminal.start.return_value = fake_terminal

            manager.start(
                session_id=session_id,
                workspace_id=uuid.uuid4(),
                container_name=f"omniai-terminal-{session_id.hex}",
            )

            with self.assertRaises(TerminalProcessError):
                manager.start(
                    session_id=session_id,
                    workspace_id=uuid.uuid4(),
                    container_name=f"omniai-terminal-{session_id.hex}",
                )

            self.assertEqual(process_class.call_count, 1)

    def test_stop_removes_session(self):
        manager = DockerTerminalManager()
        session_id = str(uuid.uuid4())

        fake_terminal = MagicMock()

        manager._processes[session_id] = fake_terminal

        result = manager.stop(session_id)

        self.assertTrue(result)
        fake_terminal.close.assert_called_once()
        self.assertIsNone(manager.get(session_id))

    def test_stop_unknown_session(self):
        manager = DockerTerminalManager()

        self.assertFalse(manager.stop(uuid.uuid4()))


class TerminalProcessReaderLifecycleTests(SimpleTestCase):

    def test_bridge_eof_before_ready_releases_start_waiter(self):
        session_id = uuid.uuid4()
        terminal = DockerTerminalProcess(
            session_id=session_id,
            workspace_id=uuid.uuid4(),
            container_name=f"omniai-terminal-{session_id.hex}",
        )

        fake_process = MagicMock()
        fake_process.stdout = io.BytesIO(b"")
        fake_process.poll.return_value = 1
        terminal.process = fake_process

        events = []
        terminal.on_event = events.append

        terminal._read_events()

        self.assertTrue(terminal._ready_event.is_set())
        self.assertTrue(terminal._closed_event.is_set())
        self.assertEqual(terminal._start_error, "BRIDGE_EXITED_BEFORE_READY")
        self.assertEqual(events[0]["type"], "error")
        self.assertEqual(events[0]["code"], "BRIDGE_EXITED_BEFORE_READY")


class TerminalManagerAutomaticCleanupTests(SimpleTestCase):

    def test_get_removes_dead_process(self):
        manager = DockerTerminalManager()
        session_id = str(uuid.uuid4())

        dead_terminal = MagicMock()
        dead_terminal.is_alive = False
        manager._processes[session_id] = dead_terminal

        self.assertIsNone(manager.get(session_id))
        self.assertNotIn(session_id, manager._processes)

    def test_exit_event_removes_process_automatically(self):
        manager = DockerTerminalManager()
        session_id = uuid.uuid4()

        with patch(
            "sandbox.services.terminal_process.DockerTerminalProcess"
        ) as process_class:
            fake_terminal = process_class.return_value

            def emit_exit():
                process_class.call_args.kwargs["on_event"]({
                    "type": "exit",
                    "code": 0,
                })
                return fake_terminal

            fake_terminal.start.side_effect = emit_exit

            result = manager.start(
                session_id=session_id,
                workspace_id=uuid.uuid4(),
                container_name=f"omniai-terminal-{session_id.hex}",
            )

        self.assertIs(result, fake_terminal)
        self.assertIsNone(manager.get(session_id))
        self.assertEqual(manager.active_count(), 0)


class TerminalManagerLifecycleTests(SimpleTestCase):

    def test_stop_all_closes_every_session(self):
        manager = DockerTerminalManager()

        first_id = str(uuid.uuid4())
        second_id = str(uuid.uuid4())

        first = MagicMock()
        second = MagicMock()

        manager._processes[first_id] = first
        manager._processes[second_id] = second

        manager.stop_all()

        first.close.assert_called_once()
        second.close.assert_called_once()
        self.assertEqual(manager.active_count(), 0)
