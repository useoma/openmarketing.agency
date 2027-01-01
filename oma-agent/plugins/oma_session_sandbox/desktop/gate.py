"""The way out of the desktop sessions: the gate of the session containers, run by this process.

Each session has two ports of its own on 127.0.0.1, one to the broker and one to the web proxy, and its rules let it use
only those. The gate adds the session's web token, so nothing in the session has it. The ports stay the same until the
session ends, and they can't be taken by another program meanwhile, because this process holds them.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
from collections.abc import Iterable
from concurrent.futures import TimeoutError as TooLate
from pathlib import Path
from types import ModuleType
from typing import Any

from plugins.oma_session_sandbox.desktop.settings import why
from plugins.oma_session_sandbox.settings import SandboxError

logger = logging.getLogger(__name__)

_HOST = "127.0.0.1"
_IDLE_S = 3600.0
_CONNECTIONS = 128  # for each port: this process has the files of all its sessions open
_ANSWER_S = 10.0


class Gates:
    def __init__(self, program: Path, broker_port: int, proxy_port: int) -> None:
        self._program, self._upstreams = program, (broker_port, proxy_port)
        self._lock = threading.Lock()
        self._code: ModuleType | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._held: dict[int, socket.socket] = {}

    def close(self, gate: Gate) -> None:
        """Nobody answers any more, but the ports stay taken until ``free``: a program of the session may still run, and its
        rules let it use them, so they must not become those of another session."""
        listeners = gate.stop()
        with self._lock:
            self._held |= {listener.getsockname()[1]: listener for listener in listeners}

    def hold(self, ports: Iterable[int]) -> tuple[int, ...]:
        """The same for the ports of a session of an earlier run. Returns which it holds for that one."""
        new: list[int] = []
        with self._lock:
            for port in ports:
                if port in self._held:
                    continue
                try:
                    self._held[port] = socket.create_server((_HOST, port), backlog=1, reuse_port=False)
                    new.append(port)
                except OSError as error:
                    logger.warning("Port %d of an ended session is not free any more: %s", port, why(error))
        return tuple(new)

    def free(self, ports: Iterable[int]) -> None:
        with self._lock:
            for port in ports:
                if (held := self._held.pop(port, None)) is not None:
                    held.close()

    def open(self, token: str) -> Gate:
        with self._lock:
            code = self._load()
            if self._loop is None or self._thread is None or not self._thread.is_alive():
                self._loop = asyncio.new_event_loop()
                self._thread = threading.Thread(target=self._loop.run_forever, name="oma-session-gates", daemon=True)  # health: allow HX012 -- one for all sessions, and it reads no profile's state
                self._thread.start()
            return Gate(self._loop, self._thread, code, self._upstreams, token)

    def _load(self) -> ModuleType:
        """The program of the container's gate. Not imported: that would write a file beside it, into the signed app."""
        if self._code is None:
            code = ModuleType("oma_gate")
            try:
                exec(compile(self._program.read_bytes(), str(self._program), "exec"), code.__dict__)
            except (OSError, SyntaxError, ImportError) as error:
                raise SandboxError(f"The way out of this session could not be made ({type(error).__name__}).") from error
            self._code = code
        return self._code


class Gate:
    def __init__(self, loop: asyncio.AbstractEventLoop, thread: threading.Thread, code: ModuleType,
                 upstreams: tuple[int, int], token: str) -> None:
        self._loop, self._thread, self._code = loop, thread, code
        self._stopped = False
        self._doors: list[Any] = []
        self._listeners: list[asyncio.Task[None]] = []
        try:
            self._call(self._start(upstreams, token))
        except BaseException as error:
            for listener in self.stop():
                listener.close()
            if isinstance(error, OSError):
                raise SandboxError(f"The way out of this session could not be made: {why(error)}.") from error
            raise
        self.broker_port, self.proxy_port = (door.sock.getsockname()[1] for door in self._doors)

    @property
    def ports(self) -> tuple[int, int]:
        return self.broker_port, self.proxy_port

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        """Where the connections of all sessions are served."""
        return self._loop

    def alive(self) -> bool:
        return self._thread.is_alive() and bool(self._listeners) and not any(task.done() for task in self._listeners)

    def renew(self, token: str) -> None:
        self._call(self._sign(token))

    def stop(self) -> list[socket.socket]:
        self._stopped, doors = True, self._doors
        try:
            self._call(self._stop(doors))
        except SandboxError as error:
            logger.warning("%s", error.reason)
        self._doors = []
        return [door.sock for door in doors]

    def _call(self, work: Any) -> None:
        if not self._thread.is_alive():
            work.close()
            raise SandboxError("The way out of this session has stopped.")
        try:
            asyncio.run_coroutine_threadsafe(work, self._loop).result(_ANSWER_S)
        except TooLate:
            raise SandboxError("The way out of this session did not answer.") from None

    # Each of these can run late, after nobody waited for it any more.
    async def _start(self, upstreams: tuple[int, int], token: str) -> None:
        if self._stopped:
            return
        signers = (None, self._code.Signer(token))
        for name, port, signer in zip(("broker", "web proxy"), upstreams, signers, strict=True):
            upstream = self._code.Upstream(name, f"tcp:{_HOST}:{port}")
            self._doors.append(self._code.Door(self._code.bind(_HOST, 0), upstream, _IDLE_S, _CONNECTIONS, signer))
        self._listeners = [asyncio.create_task(door.listen()) for door in self._doors]

    async def _sign(self, token: str) -> None:
        if self._stopped:
            raise SandboxError("The way out of this session has stopped.")
        self._doors[1].signer = self._code.Signer(token)

    async def _stop(self, doors: list[Any]) -> None:
        tasks = [*self._listeners, *(task for door in doors for task in (*door.open, *door.refused))]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._listeners = []
