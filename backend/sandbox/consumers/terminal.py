import asyncio
import json
import logging
import uuid

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from channels.db import database_sync_to_async
from django.utils import timezone

from sandbox.models import TerminalSession
from sandbox.services.terminal_process import terminal_manager
from sandbox.services.websocket_ticket_service import (
    WebSocketTicketError,
    WebSocketTicketService,
)

logger = logging.getLogger(__name__)


class TerminalConsumer(AsyncJsonWebsocketConsumer):
    PROTOCOL = "omniai.terminal.v1"
    TICKET_PREFIX = "omniai.ticket."
    MAX_MESSAGE_BYTES = 65536
    MAX_QUEUED_EVENTS = 256

    async def connect(self):
        self.session = None
        self.terminal = None
        self.event_queue = None
        self.event_task = None
        self.event_callback = None
        self.loop = None

        ticket = self._extract_ticket()

        if not ticket:
            await self.close(code=4401)
            return

        try:
            self.session = await self._consume_ticket(ticket)
        except WebSocketTicketError:
            await self.close(code=4401)
            return
        except Exception:
            logger.exception("Terminal ticket validation failed.")
            await self.close(code=4500)
            return

        route_session_id = self.scope.get(
            "url_route", {}
        ).get("kwargs", {}).get("session_id")

        try:
            route_session_id = str(uuid.UUID(route_session_id))
        except (ValueError, TypeError, AttributeError):
            await self.close(code=4403)
            return

        if route_session_id != str(self.session.pk):
            await self.close(code=4403)
            return

        self.terminal = terminal_manager.get(self.session.pk)

        if self.terminal is None or not self.terminal.is_ready:
            await self.close(code=4409)
            return

        self.loop = asyncio.get_running_loop()
        self.event_queue = asyncio.Queue(maxsize=self.MAX_QUEUED_EVENTS)

        self.event_callback = self._thread_event_callback
        self.terminal.subscribe(self.event_callback)

        await self.accept(subprotocol=self.PROTOCOL)

        self.event_task = asyncio.create_task(self._forward_events())

        await self.send_json({
            "type": "ready",
            "session_id": str(self.session.pk),
            "cols": 80,
            "rows": 24,
        })

    def _extract_ticket(self):
        protocols = self.scope.get("subprotocols", [])

        if self.PROTOCOL not in protocols:
            return None

        tickets = [
            item[len(self.TICKET_PREFIX):]
            for item in protocols
            if isinstance(item, str) and item.startswith(self.TICKET_PREFIX)
        ]

        if len(tickets) != 1:
            return None

        ticket = tickets[0]

        if not ticket or len(ticket) > 256:
            return None

        return ticket

    @database_sync_to_async
    def _consume_ticket(self, token):
        return WebSocketTicketService().consume_ticket(token=token)

    def _thread_event_callback(self, event):
        if self.loop is None or self.loop.is_closed():
            return

        self.loop.call_soon_threadsafe(self._enqueue_event, event)

    def _enqueue_event(self, event):
        if self.event_queue is None:
            return

        try:
            self.event_queue.put_nowait(event)
        except asyncio.QueueFull:
            asyncio.create_task(self.close(code=1013))

    async def _forward_events(self):
        try:
            while True:
                event = await self.event_queue.get()
                event_type = event.get("type")

                if event_type == "output":
                    await self.send_json({
                        "type": "output",
                        "encoding": "base64",
                        "data": event.get("data", ""),
                    })

                elif event_type == "exit":
                    await self.send_json({
                        "type": "exit",
                        "exit_code": event.get("exit_code"),
                    })
                    await self.close(code=1000)
                    return

                elif event_type == "error":
                    await self.send_json({
                        "type": "error",
                        "code": str(event.get("code", "TERMINAL_ERROR"))[:100],
                    })
                    await self.close(code=1011)
                    return

        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Terminal WebSocket event forwarding failed.")
            await self.close(code=1011)

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data is not None or not isinstance(text_data, str):
            await self.close(code=1003)
            return

        if len(text_data.encode("utf-8")) > self.MAX_MESSAGE_BYTES:
            await self.close(code=1009)
            return

        try:
            message = json.loads(text_data)
        except (TypeError, json.JSONDecodeError):
            await self.close(code=1007)
            return

        if not isinstance(message, dict):
            await self.close(code=1008)
            return

        message_type = message.get("type")

        try:
            if message_type == "input":
                data = message.get("data")

                if not isinstance(data, str):
                    await self.close(code=1008)
                    return

                if len(data.encode("utf-8")) > self.MAX_MESSAGE_BYTES:
                    await self.close(code=1009)
                    return

                await asyncio.to_thread(self.terminal.send_input, data)

            elif message_type == "resize":
                cols = message.get("cols")
                rows = message.get("rows")

                if (
                    isinstance(cols, bool) or not isinstance(cols, int)
                    or isinstance(rows, bool) or not isinstance(rows, int)
                    or not 10 <= cols <= 300
                    or not 5 <= rows <= 150
                ):
                    await self.close(code=1008)
                    return

                await asyncio.to_thread(
                    self.terminal.resize,
                    cols=cols,
                    rows=rows,
                )

            elif message_type == "close":
                await self.close(code=1000)

            else:
                await self.close(code=1008)

        except (ValueError, RuntimeError):
            await self.send_json({
                "type": "error",
                "code": "INVALID_TERMINAL_OPERATION",
            })
        except Exception:
            logger.exception("Terminal WebSocket operation failed.")
            await self.close(code=1011)

    async def disconnect(self, close_code):
        if self.terminal is not None and self.event_callback is not None:
            self.terminal.unsubscribe(self.event_callback)

        if self.event_task is not None:
            self.event_task.cancel()
            try:
                await self.event_task
            except asyncio.CancelledError:
                pass
