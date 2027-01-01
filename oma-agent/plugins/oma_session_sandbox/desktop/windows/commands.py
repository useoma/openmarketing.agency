"""The programs of one session on Windows. This process starts each of them in the container itself. A command has a job object
of its own, in the one of the session, so it ends with all it started and OMA never has to look for programs."""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import IO

from agent.memory_provider import spawn_context_thread
from hermes_platform.host.facts import ram_total_bytes
from plugins.oma_session_sandbox.desktop.channel import Running, Stream
from plugins.oma_session_sandbox.desktop.settings import why
from plugins.oma_session_sandbox.desktop.windows import appcontainer
from plugins.oma_session_sandbox.settings import SandboxError

_MEMORY, _PROGRAMS = 4 << 30, 2048  # the container's
# Python says this at each start where Windows doesn't tell a container the real name of a file. Nobody has to do anything about
# it: see ``session/preload``.
_SAID = b"Failed to find real location of "
_LINE = re.compile(re.escape(_SAID) + rb"[^\r\n]*\r?\n")


def _so_far(text: bytes) -> int:
    """Up to where *text*, which has no such line, can be passed on: one may have begun at its end."""
    if (begun := text.rfind(_SAID)) >= 0:
        return begun
    return next((len(text) - size for size in range(min(len(_SAID), len(text)), 0, -1) if text.endswith(_SAID[:size])), len(text))


def _without_remarks(parts: Iterable[bytes]) -> Iterator[bytes]:
    left = b""
    for part in parts:
        left = _LINE.sub(b"", left + part)
        end = _so_far(left)
        yield left[:end]
        left = left[end:]
    yield left


def _without_that(source: int) -> int:
    """What comes out of *source*, but for that line."""
    output, sink = os.pipe()

    def pass_on() -> None:
        with suppress(OSError), os.fdopen(source, "rb", 0) as comes, os.fdopen(sink, "wb", 0) as goes:  # until nobody reads it any more
            for part in _without_remarks(iter(lambda: comes.read(65536), b"")):
                _write(goes, part)

    spawn_context_thread(pass_on, name="oma-session-output").start()
    return output


def _write(sink: IO[bytes], data: bytes) -> None:
    rest = memoryview(data)
    while rest:
        rest = rest[sink.write(rest):]


@dataclass(slots=True)
class Service:
    """A program of ours that serves the session for as long as it lasts."""

    source: IO[bytes]
    sink: IO[bytes]
    job: appcontainer.Job

    def end(self) -> None:
        self.job.end()
        self.job.close()
        for pipe in (self.sink, self.source):
            with suppress(OSError, ValueError):
                pipe.close()


class Commands:
    def __init__(self, name: str, container: str, capabilities: Sequence[str]) -> None:
        """*container* is the identity of the container, and *capabilities* name the folders it may use. Raises ``OSError``."""
        self._container, self._capabilities = container, tuple(capabilities)
        self._lock = threading.Lock()
        self._jobs: dict[str, tuple[appcontainer.Job, Running | Stream]] = {}
        # Never more than three quarters of the computer's memory: Windows and the person need some too.
        self._all = appcontainer.Job(memory=min(_MEMORY, (ram_total_bytes() or _MEMORY * 2) * 3 // 4), programs=_PROGRAMS, apart=True)
        try:
            self._desktop = appcontainer.Desktop(name, container)
        except OSError:
            self._all.close()
            raise

    def serve(self, argv: Sequence[str], environment: Mapping[str, str], folder: str) -> Service:
        """A program of ours that the session needs. What it says as errors is dropped."""
        job = appcontainer.Job()
        (its_input, write), (read, its_output), errors = os.pipe(), os.pipe(), os.open(os.devnull, os.O_WRONLY)
        try:
            self._start(argv, environment, folder, (its_input, its_output, errors), job)
        except BaseException:
            job.close()
            os.close(write)
            os.close(read)
            raise
        finally:
            for file in (its_input, its_output, errors):
                os.close(file)
        return Service(os.fdopen(read, "rb"), os.fdopen(write, "wb"), job)

    def start(self, command: str, argv: Sequence[str], environment: Mapping[str, str], folder: str, stdin: int) -> Running:
        output, write = os.pipe()
        running = Running(_without_that(output), write, None)
        try:
            self._begin(command, running, argv, environment, folder, (stdin, write, write))
        except OSError as error:
            running.end(-9)
            running.close()
            raise SandboxError(f"This command could not be started: {why(error)}.") from error
        return running

    def open(self, command: str, argv: Sequence[str], environment: Mapping[str, str], folder: str, *, errors: bool) -> Stream:
        """A program with open pipes. Without *errors*, what it prints as errors is dropped."""
        (its_input, write), (read, its_output) = os.pipe(), os.pipe()
        read_errors, its_errors = os.pipe() if errors else (None, os.open(os.devnull, os.O_WRONLY))
        stream = Stream(write, read, None if read_errors is None else _without_that(read_errors), lambda: self.end(command))
        try:
            self._begin(command, stream, argv, environment, folder, (its_input, its_output, its_errors))
        except OSError as error:
            stream.end(-9)
            stream.close()
            raise SandboxError(f"This command could not be started: {why(error)}.") from error
        finally:
            for file in (its_input, its_output, its_errors):
                os.close(file)
        return stream

    def _begin(self, command: str, running: Running | Stream, argv: Sequence[str], environment: Mapping[str, str], folder: str,
               files: Sequence[int]) -> None:
        job = appcontainer.Job()
        try:
            process = self._start(argv, environment, folder, files, job)
        except BaseException:
            job.close()
            raise
        running.pid = process.pid
        running.begun.set()
        with self._lock:
            self._jobs[command] = job, running

        def wait() -> None:
            code = process.wait()
            running.end(-9 if code is None or code == appcontainer.KILLED else code)

        spawn_context_thread(wait, name="oma-session-command").start()

    def _start(self, argv: Sequence[str], environment: Mapping[str, str], folder: str, files: Sequence[int],
               job: appcontainer.Job) -> appcontainer.Process:
        return appcontainer.start(argv, environment, folder, files, container=self._container, capabilities=self._capabilities,
                                  jobs=(self._all, job), desktop=self._desktop.name)

    def end(self, command: str) -> None:
        """End it and all it started. Returns at once."""
        with self._lock:
            if (found := self._jobs.get(command)) is not None:
                found[0].end()

    def alive(self) -> frozenset[str]:
        """Which commands run or left something running."""
        with self._lock:
            for command, (job, running) in list(self._jobs.items()):
                if running.poll() is not None and not job.alive():
                    job.close()
                    del self._jobs[command]
            return frozenset(self._jobs)

    def close(self) -> bool:
        """End all programs of the session. False when one still runs."""
        self._all.end()
        ended = self._all.wait_empty()
        with self._lock:
            for job, _ in self._jobs.values():
                job.close()
            self._jobs.clear()
        self._desktop.close()
        self._all.close()
        return ended
