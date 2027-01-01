"""This process's side of ``session/inside.py``: has it start commands in the sandbox, and end them."""

from __future__ import annotations

import json
import os
import queue
import select
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import IO

from agent.memory_provider import spawn_context_thread
from plugins.oma_session_sandbox.desktop.relay import Listener, Relay
from plugins.oma_session_sandbox.desktop.settings import why
from plugins.oma_session_sandbox.settings import SandboxError

_START_S = 30.0
_ANSWER_S = 5.0
_LAST_S = 1.0  # a program's end comes in a message of its own, after the end of what it prints
_WORD = 512  # this much fits into a pipe that has room at all
_END_S = 8.0  # it asks its programs to end, waits a second and forces them


def _has_room(pipe: int) -> bool:
    """Not with ``select.select``: that takes no file number over 1023, and a process with many sessions gets there. This one
    needs no file of its own either."""
    asks = select.poll()
    asks.register(pipe, select.POLLOUT)
    return bool(asks.poll(0))


class _Started:
    """A program in the sandbox, with what Hermes needs of a ``Popen``."""

    def __init__(self) -> None:
        self.pid = 0
        self.returncode: int | None = None
        self.error: str | None = None
        self.begun, self.done = threading.Event(), threading.Event()

    def end(self, code: int) -> None:
        self.begun.set()
        self.returncode = code
        self.done.set()

    def poll(self) -> int | None:
        return self.returncode if self.done.is_set() else None

    def wait(self, timeout: float | None = None) -> int:
        if not self.done.wait(timeout):
            raise subprocess.TimeoutExpired("a command in the session", timeout or 0)
        assert self.returncode is not None
        return self.returncode

    def close(self) -> None:
        raise NotImplementedError


class Running(_Started):
    """A command. All that it prints comes out of ``stdout``."""

    def __init__(self, output: int, write: int, listener: Listener | None) -> None:
        """*write* is the end of *output* that the command prints to. This keeps it until the command ends, for a last word."""
        super().__init__()
        self._relay = Relay(output, listener) if listener is not None else None
        self.stdout: IO[str] = os.fdopen(self._relay.output if self._relay else output, "r", encoding="utf-8", errors="replace")  # windows-footgun: ok — a pipe, not a file
        self._write: int | None = write
        self._last_word = b""
        self._then: Callable[[], object] = lambda: None

    def explain(self, why: str) -> None:
        """OMA is about to end the command. *why* becomes the last thing it prints."""
        self._last_word = f"\n{why}\n".encode()[:_WORD]

    def then(self, work: Callable[[], object]) -> None:
        """Have *work* done when the command has ended, or now when it has."""
        self._then = work
        if self._write is None:
            work()

    def end(self, code: int) -> None:
        self.begun.set()
        write, self._write = self._write, None
        if write is not None:
            with suppress(OSError):  # nobody reads it any more
                if self._last_word and _has_room(write):  # else its reader is stuck, and this must not be
                    os.write(write, self._last_word)
            os.close(write)
            self._then()
        if self._relay is None:
            super().end(code)
        else:
            self._relay.ended(lambda: super(Running, self).end(code))

    def kill(self) -> None:
        """The backend asked the sandbox to end the command with all it started. There is no client besides it."""

    def close(self) -> None:
        self.stdout.close()


class Stream(_Started):
    """A program with open pipes."""

    def __init__(self, stdin: int, stdout: int, stderr: int | None, end: Callable[[], None]) -> None:
        super().__init__()
        self.stdin, self.stdout = os.fdopen(stdin, "wb"), os.fdopen(stdout, "rb")
        self.stderr = os.fdopen(stderr, "rb") if stderr is not None else None
        self._end = end
        self._in_use: set[IO[bytes]] = set()  # each has a thread that closes it

    def __enter__(self) -> Stream:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def kill(self) -> None:
        self._end()

    terminate = kill

    def communicate(self, data: bytes | None = None, timeout: float | None = None) -> tuple[bytes, bytes | None]:
        """Raises ``TimeoutExpired`` as a ``Popen`` does, and then the program still runs."""
        read: dict[IO[bytes], bytes] = {}
        failed: list[Exception] = []

        def drain(pipe: IO[bytes]) -> None:
            try:
                read[pipe] = pipe.read()
            except (OSError, ValueError) as error:  # someone closed it meanwhile
                failed.append(error)
            finally:
                pipe.close()

        def write(pipe: IO[bytes]) -> None:
            with suppress(OSError):  # it doesn't want all of it
                pipe.write(data or b"")
            with suppress(OSError):
                pipe.close()

        work = []
        for pipe, use in ((self.stdin, write), (self.stdout, drain), (self.stderr, drain)):
            if pipe is not None:
                thread = spawn_context_thread(use, name="oma-session-stream", args=(pipe,))
                thread.start()
                self._in_use.add(pipe)
                work.append(thread)
        end = None if timeout is None else time.monotonic() + timeout
        for thread in work:
            thread.join(None if end is None else max(0.0, end - time.monotonic()))
            if thread.is_alive():
                raise subprocess.TimeoutExpired("a program in the session", timeout or 0)
        if failed:
            raise failed[0]
        self.wait(None if end is None else max(_LAST_S, end - time.monotonic()))
        return read[self.stdout], read[self.stderr] if self.stderr is not None else None

    def close(self) -> None:
        """Not what ``communicate`` still uses: to close that would wait for the program. It is closed when the program ends."""
        for pipe in (self.stdin, self.stdout, self.stderr):
            if pipe is not None and pipe not in self._in_use:
                with suppress(OSError):
                    pipe.close()


class Channel:
    def __init__(self, argv: Sequence[str], environment: Mapping[str, str], folder: Path) -> None:
        self._socket, other = socket.socketpair()
        self._sending, self._asking = threading.Lock(), threading.Lock()
        self._commands: dict[str, Running | Stream] = {}
        self._answers: queue.SimpleQueue[dict[str, object] | None] = queue.SimpleQueue()
        self._asked = 0
        self._ready, self._closed, self._works = threading.Event(), False, False
        self._said = tempfile.TemporaryFile()  # until the session ends
        try:
            self._process = subprocess.Popen(
                [*argv, str(other.fileno())], pass_fds=[other.fileno()], env=dict(environment), cwd=folder,
                stdin=subprocess.DEVNULL, stdout=self._said, stderr=self._said, start_new_session=True)  # detached-spawn: ok — ends when the channel closes
        except OSError as error:
            self._socket.close()
            self._said.close()
            raise SandboxError(f"This session's sandbox could not be started: {why(error)}.") from error
        finally:
            other.close()
        self.pid = self._process.pid  # sandbox-exec becomes the program it starts
        self._reader = spawn_context_thread(self._read, name="oma-session-channel")
        try:
            self._reader.start()
        except RuntimeError:  # no more threads: nobody will have this channel, and the program ends itself without one
            self._socket.close()
            self._said.close()
            raise

    def wait_ready(self) -> None:
        if not self._ready.wait(_START_S) or not self._works:
            said: list[str] = []
            with suppress(ValueError):  # someone closed the session meanwhile
                self._said.seek(max(0, self._said.seek(0, os.SEEK_END) - 4000))  # why it ended is what it said last
                said = self._said.read(4000).decode(errors="replace").strip().splitlines()
            raise SandboxError(f"This session's sandbox did not start{f': {said[-1][:300]}' if said else '.'}")

    def alive(self) -> bool:
        return not self._closed and self._process.poll() is None and self._reader.is_alive()

    def start(self, command: str, argv: Sequence[str], environment: Mapping[str, str], folder: Path, stdin: int,
              script: str | None, known: Callable[[int], bool], listener: Listener | None = None) -> Running:
        """The command waits until *known* says that its pid is the one of a program of this session. *listener* hears what it
        prints."""
        output, write = os.pipe()
        running = Running(output, write, listener)
        self._begin(running, command, argv, environment, folder, [stdin, write], script, known)
        return running

    def open(self, command: str, argv: Sequence[str], environment: Mapping[str, str], folder: Path,
             known: Callable[[int], bool], *, errors: bool) -> Stream:
        """The same for a program with open pipes. Without *errors*, what it prints as errors is dropped."""
        (its_input, write), (read, its_output) = os.pipe(), os.pipe()
        read_errors, its_errors = os.pipe() if errors else (None, os.open(os.devnull, os.O_WRONLY))
        stream = Stream(write, read, read_errors, lambda: self.end(command))
        its = [its_input, its_output, its_errors]
        try:
            self._begin(stream, command, argv, environment, folder, its, None, known)
        finally:
            for file in its:
                os.close(file)
        return stream

    def _begin(self, running: Running | Stream, command: str, argv: Sequence[str], environment: Mapping[str, str], folder: Path,
               files: Sequence[int], script: str | None, known: Callable[[int], bool]) -> None:
        self._commands[command] = running
        try:
            self._send({"do": "start", "id": command, "argv": argv, "env": dict(environment), "cwd": str(folder),
                        "script": script}, files)
        except OSError as error:
            running.close()
            if self._commands.pop(command, None) is not None:  # else the reader has ended it
                running.end(-9)
            raise SandboxError("This session's sandbox ended while a command was starting.") from error
        if not running.begun.wait(_START_S) or not running.pid:
            running.close()
            if not running.begun.is_set():  # no answer yet: it may still come, and nobody waits for it
                self.end(command)
                if self._commands.pop(command, None) is not None:
                    running.end(-9)
            raise SandboxError(f"A command could not be started in this session's sandbox: {running.error or 'no answer'}.")
        if not known(running.pid):
            running.close()
            self.end(command)
            raise SandboxError("The system doesn't confirm that this command is closed in, so it did not run.")
        with suppress(OSError):  # then it ends without having run, and the caller hears that
            self._send({"do": "go", "id": command})

    def explain(self, commands: Iterable[str], why: str) -> None:
        """*commands* are about to be ended. Those that still run say *why* at the end."""
        for command in commands:
            if isinstance(running := self._commands.get(command), Running):
                running.explain(why)

    def end(self, command: str) -> None:
        """End it and all it started. Returns at once."""
        with suppress(OSError):  # it is gone, and everything it started is ended with the session
            self._send({"do": "end", "id": command})

    def commands(self) -> frozenset[str] | None:
        """Which commands run or left something running. None when it doesn't say."""
        with self._asking:
            self._asked += 1
            try:
                self._send({"do": "alive", "n": self._asked})
                while (answer := self._answers.get(timeout=_ANSWER_S)) is not None:
                    if answer.get("n") == self._asked and isinstance(alive := answer.get("alive"), list):
                        return frozenset(str(name) for name in alive)
            except (OSError, queue.Empty):
                pass
            return None

    def close(self) -> bool:
        """End everything in the sandbox and the sandbox. Returns whether its first program has ended."""
        if not self._closed:
            self._closed = True
            with suppress(OSError):
                self._send({"do": "close"})
            with suppress(OSError):
                self._socket.shutdown(socket.SHUT_WR)
        ended = True
        try:
            self._process.wait(_END_S)
        except subprocess.TimeoutExpired:
            ended = False
            with suppress(OSError):  # nobody listens to it any more
                self._socket.shutdown(socket.SHUT_RDWR)
        self._reader.join(_ANSWER_S)
        self._socket.close()
        self._said.close()
        return ended

    def reap(self) -> None:
        with suppress(subprocess.TimeoutExpired):
            self._process.wait(1)

    def _send(self, words: Mapping[str, object], files: Sequence[int] = ()) -> None:
        body = json.dumps(words).encode()
        with self._sending:
            socket.send_fds(self._socket, [len(body).to_bytes(8, "big")], list(files))
            self._socket.sendall(body)

    def _read(self) -> None:
        with suppress(OSError, ValueError, AttributeError, TypeError), self._socket.makefile("rb") as answers:
            for line in answers:
                self._hear(json.loads(line))
        self._ready.set()
        self._answers.put(None)
        with suppress(KeyError):  # none is left
            while True:  # nobody will say how they ended
                self._commands.popitem()[1].end(-9)

    def _hear(self, words: dict[str, object]) -> None:
        if "ready" in words:
            self._works = True
            self._ready.set()
        elif "n" in words:
            self._answers.put(words)
        elif (running := self._commands.get(str(words.get("id")))) is None:
            pass
        elif "pid" in words:
            running.pid = int(str(words["pid"]))
            running.begun.set()
        else:
            self._commands.pop(str(words["id"]), None)
            running.error = str(words["error"]) if "error" in words else None
            running.end(int(str(words.get("code", 126))))
