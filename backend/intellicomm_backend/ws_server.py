"""WebSocket server (contracts-events.md §1, §3, §4).

* Listens on 127.0.0.1 only.
* On connect: sends the snapshot (status, vocabulary, settings, profiles,
  page, cursor, sentence, suggestions, history).
* Broadcasts every controller event to all clients.
* Answers every command with an ``ack`` (after the state events it caused).
* Never lets one bad message or client crash the server.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
from typing import Any, Optional

from websockets.asyncio.server import ServerConnection, broadcast, serve
from websockets.exceptions import ConnectionClosed

from .controller import CommandError, Controller

log = logging.getLogger(__name__)

PROTOCOL_V = 2
MAX_MESSAGE = 256 * 1024


def _ts() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def envelope(type_: str, payload: dict) -> str:
    msg = {"v": PROTOCOL_V, "type": type_, "ts": _ts()}
    msg.update(payload)
    return json.dumps(msg, ensure_ascii=False)


class WsServer:
    def __init__(self, controller: Controller, host: str = "127.0.0.1", port: int = 8765):
        self.controller = controller
        self.host = host
        self.port = port
        self.clients: set[ServerConnection] = set()
        self._server = None
        controller.emit_fn = self.emit

    # ------------------------------------------------------------ server
    async def start(self) -> None:
        self._server = await serve(self._handler, self.host, self.port, max_size=MAX_MESSAGE)
        sock = next(iter(self._server.sockets))
        self.port = sock.getsockname()[1]
        log.info("WebSocket server on ws://%s:%d", self.host, self.port)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    def emit(self, type_: str, payload: dict) -> None:
        if self.clients:
            broadcast(self.clients, envelope(type_, payload))

    async def _send_snapshot(self, ws: ServerConnection) -> None:
        for type_, payload in self.controller.snapshot():
            await ws.send(envelope(type_, payload))

    async def _handler(self, ws: ServerConnection) -> None:
        log.info("client connected: %s", ws.remote_address)
        try:
            await self._send_snapshot(ws)
            self.clients.add(ws)
            async for raw in ws:
                try:
                    await self._on_message(ws, raw)
                except ConnectionClosed:
                    raise
                except Exception:
                    log.exception("unhandled error for message %r", raw[:200])
                    await self._ack(ws, None, False, "internal error")
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)
            log.info("client disconnected: %s", ws.remote_address)

    # ---------------------------------------------------------- commands
    async def _ack(self, ws: ServerConnection, request_id: Optional[str], ok: bool,
                   error: Optional[str] = None, result: Any = None) -> None:
        await ws.send(envelope("ack", {"request_id": request_id, "ok": ok, "error": error,
                                       "result": result}))

    async def _on_message(self, ws: ServerConnection, raw: Any) -> None:
        if isinstance(raw, bytes):
            await self._ack(ws, None, False, "binary messages are not supported")
            return
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            await self._ack(ws, None, False, "invalid JSON")
            return
        if not isinstance(msg, dict):
            await self._ack(ws, None, False, "message must be a JSON object")
            return
        rid = msg.get("request_id")
        if rid is not None and not isinstance(rid, str):
            rid = str(rid)
        if msg.get("v", PROTOCOL_V) != PROTOCOL_V:
            await self._ack(ws, rid, False, f"unsupported version {msg.get('v')!r}")
            return
        if msg.get("type") != "command" or not isinstance(msg.get("command"), str):
            await self._ack(ws, rid, False, 'expected {"type": "command", "command": ...}')
            return
        name = msg["command"]
        args = {k: v for k, v in msg.items()
                if k not in ("v", "type", "ts", "command", "request_id")}
        try:
            result = self.controller.handle_command(name, args)
        except CommandError as exc:
            if exc.code == "not_in_simulation":
                await ws.send(envelope("error", {"code": exc.code, "message": exc.message}))
            await self._ack(ws, rid, False, f"{exc.code}: {exc.message}"
                            if exc.code != "invalid" else exc.message)
            return
        finally:
            # Simulation: deliver mock frames caused by the command (e.g. SWITCH).
            self.controller.link.poke()
        if name == "get_state":
            await self._send_snapshot(ws)
        await self._ack(ws, rid, True, None, result)
