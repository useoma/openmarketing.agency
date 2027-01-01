"""The way out of a session on Windows. Its container has no network at all, so the two ports of its ``Gate`` can't be reached
from there. The session's relay (``session/inside.py``) has two of its own in the container, and this end passes on what comes."""

from __future__ import annotations

import asyncio
import socket
import threading
from concurrent.futures import TimeoutError as TooLate
from typing import IO

from plugins.oma_session_sandbox.desktop.gate import Gate
from plugins.oma_session_sandbox.desktop.windows.session import wire
from plugins.oma_session_sandbox.settings import SandboxError

_START_S = 30.0
_DOORS = (b"broker", b"web proxy")


class Way:
    def __init__(self, gate: Gate, source: IO[bytes], sink: IO[bytes]) -> None:
        """*source* and *sink* are the output and the input of the relay."""
        self._gate, self._loop = gate, gate.loop
        self._ports: tuple[int, ...] = ()
        self._open, self._ended = threading.Event(), threading.Event()
        self._wire: wire.Wire | None = None
        self._call(self._start(source, sink))

    def wait_ready(self) -> tuple[int, int]:
        """The ports in the container, of the broker and of the web proxy."""
        if not self._open.wait(_START_S) or len(self._ports) != len(_DOORS):
            raise SandboxError("The way out of this session did not start.")
        return self._ports[0], self._ports[1]

    def alive(self) -> bool:
        return self._open.is_set() and not self._ended.is_set()

    def close(self) -> None:
        if not self._ended.is_set() and self._gate.alive():
            self._call(self._stop())

    def _call(self, work) -> None:
        try:
            asyncio.run_coroutine_threadsafe(work, self._loop).result(_START_S)
        except TooLate:
            raise SandboxError("The way out of this session did not answer.") from None

    async def _start(self, source: IO[bytes], sink: IO[bytes]) -> None:
        self._wire = wire.Wire(source, sink, self._loop, self._hear)
        self._watch = self._loop.create_task(self._until_lost())

    async def _until_lost(self) -> None:
        assert self._wire is not None
        await self._wire.lost.wait()
        self._ended.set()
        self._open.set()

    async def _stop(self) -> None:
        assert self._wire is not None
        self._wire.close()

    def _hear(self, kind: int, number: int, body: bytes) -> None:
        """Raises ``ValueError`` for what the relay doesn't send: then something else does, and the way is closed."""
        assert self._wire is not None
        if kind == wire.HELLO:
            ports = tuple(int(port) for port in body.decode("ascii").split())
            if self._open.is_set() or len(ports) != len(_DOORS) or not all(0 < port < 65536 for port in ports):
                raise ValueError
            self._ports = ports
            self._open.set()
        elif body in _DOORS and len(self._wire.lines) < 2 * wire.MOST:  # some that ended there are still ending here
            self._wire.connect(number, self._enter(self._gate.ports[_DOORS.index(body)]))
        else:
            raise ValueError

    async def _enter(self, port: int) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setblocking(False)
            await self._loop.sock_connect(sock, ("127.0.0.1", port))
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except BaseException:
            sock.close()
            raise
        return sock
