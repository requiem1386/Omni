import base64
import json
import logging
import subprocess
import threading
import time
import uuid


logger = logging.getLogger(__name__)


class TerminalProcessError(RuntimeError):
    pass


class DockerTerminalProcess:
    DISTRO = "Debian13"
    BRIDGE = "/usr/local/bin/omniai-terminal-bridge.py"
    MAX_INPUT_BYTES = 65536

    def __init__(
        self,
        *,
        session_id,
        workspace_id,
        container_name,
        image="omniai-python:3.14",
        memory_limit_mb=512,
        cpu_limit=1.0,
        pids_limit=64,
        timeout_seconds=1800,
        on_event=None,
    ):
        self.session_id = str(uuid.UUID(str(session_id)))
        self.workspace_id = str(uuid.UUID(str(workspace_id)))

        if container_name != f"omniai-terminal-{self.session_id.replace('-', '')}":
            raise ValueError("Invalid terminal container name.")

        self.container_name = container_name
        self.image = image
        self.memory_limit_mb = memory_limit_mb
        self.cpu_limit = cpu_limit
        self.pids_limit = pids_limit
        self.timeout_seconds = timeout_seconds
        self.on_event = on_event
        self._event_subscribers = set()
        self._subscriber_lock = threading.Lock()

        self.process = None
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._ready_event = threading.Event()
        self._closed_event = threading.Event()
        self._reader_thread = None
        self._stderr_thread = None
        self._exit_event = None
        self._start_error = None
        self._error_event_seen = False
        self._stderr_tail = bytearray()

    @property
    def is_alive(self):
        return (
            self.process is not None
            and self.process.poll() is None
            and not self._closed_event.is_set()
        )

    @property
    def is_ready(self):
        return self._ready_event.is_set() and self.is_alive

    @property
    def exit_event(self):
        return self._exit_event

    def start(self, ready_timeout=20):
        if self.process is not None:
            raise TerminalProcessError("Terminal process has already started.")

        command = [
            "wsl", "-d", self.DISTRO, "-u", "root", "--",
            "python3", self.BRIDGE,
            "--workspace-id", self.workspace_id,
            "--container-name", self.container_name,
            "--image", self.image,
            "--memory-mb", str(self.memory_limit_mb),
            "--cpu", str(self.cpu_limit),
            "--pids", str(self.pids_limit),
            "--timeout", str(self.timeout_seconds),
        ]

        try:
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                shell=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise TerminalProcessError("Could not start WSL terminal bridge.") from exc

        self._reader_thread = threading.Thread(
            target=self._read_events,
            name=f"terminal-reader-{self.session_id[:8]}",
            daemon=True,
        )
        self._stderr_thread = threading.Thread(
            target=self._read_stderr,
            name=f"terminal-stderr-{self.session_id[:8]}",
            daemon=True,
        )

        self._reader_thread.start()
        self._stderr_thread.start()

        if not self._ready_event.wait(timeout=ready_timeout):
            self.close()
            if self._start_error:
                raise TerminalProcessError(self._start_error)
            raise TerminalProcessError("Terminal bridge readiness timeout.")

        if self._start_error:
            self.close()
            raise TerminalProcessError(self._start_error)

        return self

    def _read_events(self):
        try:
            while self.process and self.process.stdout:
                line = self.process.stdout.readline()

                if not line:
                    break

                if len(line) > 2 * 1024 * 1024:
                    raise TerminalProcessError("Bridge event exceeded size limit.")

                try:
                    event = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise TerminalProcessError("Invalid bridge event.") from exc

                if not isinstance(event, dict):
                    raise TerminalProcessError("Invalid bridge event structure.")

                event_type = event.get("type")

                if event_type == "ready":
                    self._ready_event.set()

                elif event_type == "error":
                    self._start_error = str(event.get("code", "BRIDGE_ERROR"))
                    self._error_event_seen = True
                    self._ready_event.set()

                elif event_type == "exit":
                    self._exit_event = event
                    self._closed_event.set()

                self._dispatch_event(event)

        except Exception:
            logger.exception(
                "Terminal bridge reader failed for session %s",
                self.session_id,
            )
            self._start_error = self._start_error or "BRIDGE_READER_FAILED"
            self._ready_event.set()

        finally:
            if self.process and self.process.poll() is None:
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        self.process.terminate()
                        self.process.wait(timeout=2)
                    except (subprocess.TimeoutExpired, OSError):
                        try:
                            self.process.kill()
                            self.process.wait(timeout=2)
                        except (subprocess.TimeoutExpired, OSError):
                            logger.exception("Could not stop terminal bridge %s", self.session_id)

            if self._exit_event is None and not self._error_event_seen:
                code = (
                    self._start_error
                    or ("BRIDGE_EXITED_BEFORE_READY" if not self._ready_event.is_set()
                        else "BRIDGE_CONNECTION_CLOSED")
                )
                self._start_error = self._start_error or code
                self._error_event_seen = True
                self._dispatch_event({"type": "error", "code": code})

            self._ready_event.set()
            self._closed_event.set()

    def _read_stderr(self):
        if not self.process or not self.process.stderr:
            return

        try:
            while True:
                chunk = self.process.stderr.read(4096)
                if not chunk:
                    break

                self._stderr_tail.extend(chunk)

                if len(self._stderr_tail) > 8192:
                    del self._stderr_tail[:-8192]

        except (OSError, ValueError):
            pass

    def subscribe(self, callback):
        if not callable(callback):
            raise ValueError("Terminal event subscriber must be callable.")

        with self._subscriber_lock:
            self._event_subscribers.add(callback)

    def unsubscribe(self, callback):
        with self._subscriber_lock:
            self._event_subscribers.discard(callback)

    def _dispatch_event(self, event):
        callbacks = []

        if self.on_event is not None:
            callbacks.append(self.on_event)

        with self._subscriber_lock:
            callbacks.extend(tuple(self._event_subscribers))

        for callback in callbacks:
            try:
                callback(event)
            except Exception:
                logger.exception(
                    "Terminal event callback failed for session %s",
                    self.session_id,
                )

    def _send_control(self, event):
        if not self.process or not self.process.stdin or not self.is_alive:
            raise TerminalProcessError("Terminal process is not running.")

        payload = (
            json.dumps(event, separators=(",", ":")).encode("utf-8") + b"\n"
        )

        try:
            with self._write_lock:
                self.process.stdin.write(payload)
                self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError) as exc:
            raise TerminalProcessError("Terminal input channel is closed.") from exc

    def send_input(self, data):
        if not isinstance(data, (str, bytes)):
            raise ValueError("Terminal input must be text or bytes.")

        encoded = data.encode("utf-8") if isinstance(data, str) else data

        if len(encoded) > self.MAX_INPUT_BYTES:
            raise ValueError("Terminal input exceeds 64 KiB.")

        if not encoded:
            return

        self._send_control({
            "type": "input",
            "data": base64.b64encode(encoded).decode("ascii"),
        })

    def resize(self, *, cols, rows):
        if (
            isinstance(cols, bool) or not isinstance(cols, int)
            or isinstance(rows, bool) or not isinstance(rows, int)
            or not 10 <= cols <= 300
            or not 5 <= rows <= 150
        ):
            raise ValueError("Invalid terminal dimensions.")

        self._send_control({
            "type": "resize",
            "cols": cols,
            "rows": rows,
        })

    def close(self, wait_timeout=5):
        process = self.process

        if process is None:
            self._closed_event.set()
            return

        if process.poll() is None and process.stdin:
            try:
                self._send_control({"type": "close"})
            except TerminalProcessError:
                pass

        try:
            process.wait(timeout=wait_timeout)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        finally:
            self._closed_event.set()

            for stream in (process.stdin, process.stdout, process.stderr):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass

    def get_stderr(self):
        return self._stderr_tail.decode("utf-8", errors="replace")


class DockerTerminalManager:
    def __init__(self):
        self._processes = {}
        self._lock = threading.RLock()

    def _remove_if_same(self, session_id, terminal):
        with self._lock:
            if self._processes.get(session_id) is terminal:
                self._processes.pop(session_id, None)

    def start(self, **kwargs):
        session_id = str(uuid.UUID(str(kwargs["session_id"])))
        user_callback = kwargs.pop("on_event", None)
        terminal = None

        def dispatch(event):
            try:
                if user_callback is not None:
                    user_callback(event)
            finally:
                if event.get("type") in {"exit", "error"} and terminal is not None:
                    self._remove_if_same(session_id, terminal)

        kwargs["on_event"] = dispatch

        with self._lock:
            existing = self._processes.get(session_id)
            if existing is not None and existing.is_alive:
                raise TerminalProcessError("Terminal session already exists.")
            if existing is not None:
                self._processes.pop(session_id, None)

            terminal = DockerTerminalProcess(**kwargs)
            self._processes[session_id] = terminal

        try:
            terminal.start()
            return terminal
        except Exception:
            self._remove_if_same(session_id, terminal)
            terminal.close()
            raise

    def get(self, session_id):
        session_id = str(uuid.UUID(str(session_id)))

        with self._lock:
            terminal = self._processes.get(session_id)
            if terminal is not None and not terminal.is_alive:
                self._processes.pop(session_id, None)
                return None
            return terminal

    def stop(self, session_id):
        session_id = str(uuid.UUID(str(session_id)))

        with self._lock:
            terminal = self._processes.pop(session_id, None)

        if terminal is not None:
            terminal.close()

        return terminal is not None

    def stop_all(self):
        with self._lock:
            sessions = list(self._processes.items())
            self._processes.clear()

        for _, terminal in sessions:
            try:
                terminal.close()
            except Exception:
                logger.exception("Failed to stop terminal process.")

    def active_count(self):
        with self._lock:
            dead_ids = [
                session_id
                for session_id, terminal in self._processes.items()
                if not terminal.is_alive
            ]
            for session_id in dead_ids:
                self._processes.pop(session_id, None)

            return len(self._processes)


terminal_manager = DockerTerminalManager()
