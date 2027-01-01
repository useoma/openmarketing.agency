"""The web connections of a session, over two pipes. Its programs can open none out of their container. So its relay
(``inside.py``) takes them in there, and OMA's process makes the real ones. Both ends are this file, and OMA's end trusts
nothing that comes: a program of the session can have changed the relay.

Everything is a small piece with the number of its connection. Each connection may have only ``WINDOW`` bytes on the way, so
one that nobody reads holds up no other. Standard library only."""

from __future__ import annotations

import asyncio
import queue
import socket
import struct
import sys
import threading
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import IO

HELLO, OPEN, DATA, MORE, END, GONE = range(6)  # MORE: that many bytes were passed on. END: nothing more follows. GONE: it broke
CHUNK, WINDOW = 64 * 1024, 256 * 1024
MOST = 256  # connections of one session at once
_HEAD = struct.Struct("<BII")
_WAITING = 1024  # pieces that came and that nobody has looked at yet
_UNREAD = 1 << 18  # pieces that the other end doesn't take. So many only when it doesn't want to
_RESET = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)  # for SO_LINGER: the close is not the end of an answer


class Wire:
    """``wire.lost`` is set when the other end is gone. All of it belongs to the thread of *loop*."""

    def __init__(self, source: IO[bytes], sink: IO[bytes], loop: asyncio.AbstractEventLoop,
                 hear: Callable[[int, int, bytes], None]) -> None:
        """*hear* gets what belongs to no connection that is open: ``HELLO`` and ``OPEN``."""
        self._source, self._sink, self._loop, self._tell = source, sink, loop, hear
        self.lines: dict[int, Line] = {}
        self.lost = asyncio.Event()
        self._room = threading.Semaphore(_WAITING)
        self._out: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        for work in (self._read, self._write):
            threading.Thread(target=work, name="oma-session-wire", daemon=True).start()  # health: allow HX012 -- it only carries bytes

    def send(self, kind: int, number: int, body: bytes = b"") -> None:
        if self._out.qsize() > _UNREAD:
            self.close()
        self._out.put(_HEAD.pack(kind, number, len(body)) + body)

    def connect(self, number: int, made: Awaitable[socket.socket]) -> Line:
        self.lines[number] = line = Line(self, number, made)
        return line

    def close(self) -> None:
        """End every connection, and say so to nobody."""
        if not self.lost.is_set():
            self.lost.set()
            self._out.put(None)
            for line in list(self.lines.values()):
                line.task.cancel()

    def _hear(self, kind: int, number: int, body: bytes) -> None:
        self._room.release()
        if self.lost.is_set():
            return
        try:
            if (line := self.lines.get(number)) is not None and kind != HELLO:
                line.hear(kind, body)
            elif kind in {HELLO, OPEN}:
                self._tell(kind, number, body)
        except ValueError:  # not what this file sends
            self.close()

    def _read(self) -> None:
        with suppress(OSError, ValueError, RuntimeError):  # the pipe or the loop is closed
            while len(head := self._source.read(_HEAD.size)) == _HEAD.size:
                kind, number, size = _HEAD.unpack(head)
                if size > CHUNK or len(body := self._source.read(size)) < size:
                    break
                self._room.acquire()
                self._loop.call_soon_threadsafe(self._hear, kind, number, body)
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self.close)

    def _write(self) -> None:
        with suppress(OSError, ValueError):
            while (piece := self._out.get()) is not None:
                self._sink.write(piece)
                if self._out.empty():
                    self._sink.flush()
        with suppress(OSError, ValueError):
            self._sink.close()


class Line:
    """One connection: a socket here, and the other end of the wire. Either side may finish sending first."""

    def __init__(self, wire: Wire, number: int, made: Awaitable[socket.socket]) -> None:
        self._wire, self._number, self._made = wire, number, made
        self._loop = asyncio.get_running_loop()
        self._may, self._room = WINDOW, asyncio.Event()  # how much the other end still takes
        self._has, self._came = 0, asyncio.Queue[bytes]()
        self.task = self._loop.create_task(self._run())

    def hear(self, kind: int, body: bytes) -> None:
        if kind == DATA:
            self._has += len(body)
            if not body or self._has > WINDOW:
                raise ValueError
            self._came.put_nowait(body)
        elif kind == MORE and len(body) == 4:
            self._may = min(WINDOW, self._may + int.from_bytes(body, "little"))
            self._room.set()
        elif kind == END:
            self._came.put_nowait(b"")
        elif kind == GONE:
            self.task.cancel()
        else:
            raise ValueError

    async def _run(self) -> None:
        sock, whole = None, False
        try:
            sock = await self._made
            async with asyncio.TaskGroup() as both:
                both.create_task(self._from(sock))
                both.create_task(self._to(sock))
            whole = True
        except* OSError:
            pass  # one side left. The other one hears that below
        finally:
            del self._wire.lines[self._number]
            if not whole:
                self._wire.send(GONE, self._number)
                if sock is not None:  # so that nobody takes half an answer for all of it
                    with suppress(OSError):
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, _RESET)
            if sock is not None:
                sock.close()

    async def _from(self, sock: socket.socket) -> None:
        while True:
            while self._may <= 0:
                self._room.clear()
                await self._room.wait()
            data = await self._loop.sock_recv(sock, min(CHUNK, self._may))
            if not data:
                self._wire.send(END, self._number)
                return
            self._may -= len(data)
            self._wire.send(DATA, self._number, data)

    async def _to(self, sock: socket.socket) -> None:
        while data := await self._came.get():
            await self._loop.sock_sendall(sock, data)
            self._has -= len(data)
            self._wire.send(MORE, self._number, len(data).to_bytes(4, "little"))
        sock.shutdown(socket.SHUT_WR)
