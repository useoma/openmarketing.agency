"""One session of OMA Desktop on Windows, and every command that runs in it."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from contextlib import suppress
from secrets import token_hex
from tempfile import TemporaryFile
from typing import TYPE_CHECKING

from agent.terminal_env_provider import ShellScript, TerminalEnvironment
from hermes_cli.oma_broker.protocol import CAMOFOX_PREFIX
from plugins.oma_session_sandbox.backend import _WORDS, SessionBackend
from plugins.oma_session_sandbox.desktop.channel import Running, Stream
from plugins.oma_session_sandbox.desktop.settings import why
from plugins.oma_session_sandbox.desktop.windows.box import Box
from plugins.oma_session_sandbox.desktop.windows.files import Files
from plugins.oma_session_sandbox.passes import COMMAND_ENV, Keeper
from plugins.oma_session_sandbox.settings import SandboxError

if TYPE_CHECKING:
    from plugins.oma_session_sandbox.desktop.windows.launcher import WindowsLauncher
    from terminal_backends.session_origin import Origin

# Windows gives every program of a container folders of its own for these, which the session's file tools don't know.
_FOLDERS = ("TEMP", "TMP", "LOCALAPPDATA")


class WindowsBackend(SessionBackend):
    _launcher: WindowsLauncher
    _box: Box
    own_variables = _WORDS  # each command has its own: none is kept for the next one

    def __init__(self, launcher: WindowsLauncher, origin: Origin, kind: str, *, fixed_origin: bool = False) -> None:
        super().__init__(launcher, origin, kind, fixed_origin=fixed_origin)

    # --- what the environment needs to know
    @property
    def home(self) -> str:
        return str(self._box.home)

    @property
    def scratch(self) -> str:
        return str(self._box.temp)

    @property
    def camofox(self) -> str:
        return f"http://127.0.0.1:{self._box.broker_port}{CAMOFOX_PREFIX}"

    @property
    def files(self) -> Files:
        with self._lock:
            self._need_container()
            return self._box.files

    def inside(self, path: str) -> str:
        return self._box.place.inside(path)

    def outside(self, path: str) -> str:
        return self._box.place.outside(path)

    def start_folder(self, cwd: str) -> str:
        return super().start_folder(self.outside(cwd))

    def exec_prefix(self, *, user: str | None = None, interactive: bool = True) -> list[str]:
        """None: such a program would run outside. See ``open_stream``."""
        return []

    def which(self, name: str) -> str | None:
        """The program that a command would start by this *name*."""
        with self._lock:
            self._need_container()
            folders = self._box.environment["PATH"].split(os.pathsep)
        return next(filter(None, (shutil.which(os.path.join(folder, name)) for folder in folders)), None)

    def open_stream(self, argv: Sequence[str], *, stderr: int = subprocess.DEVNULL, folder: str | None = None) -> Stream:
        """A program with open pipes. It gets no pass, and it ends with its caller's ``kill`` or with the session."""
        with self._lock:
            self._need_container()
            box = self._box
            return box.commands.open(token_hex(8), argv, box.environment, self.inside(folder or self.home),
                                     errors=stderr == subprocess.PIPE)

    def open(self, *, cwd: str, timeout: int, scratch: str, persistent: bool = True) -> TerminalEnvironment:
        from terminal_backends.powershell import PowerShellTransport  # health: allow PLC0415 -- the backends load this plugin

        return PowerShellTransport(self, cwd, timeout, scratch, persistent)

    # --- commands
    def prepare(self, command: str, cwd: str) -> str:
        return self._box.place.words(command)

    def _exec(self, container: str, request: ShellScript, values: dict[str, str]) -> Running:  # ty: ignore[invalid-method-override]
        box, command = self._box, values[COMMAND_ENV]
        own = "; ".join(f"$env:{name} = '{box.environment[name]}'" for name in _FOLDERS)  # no name here has a quote
        script = box.scripts / f"{command}.ps1"
        try:
            script.write_text(f"{own}\n{request.script}", encoding="utf-8", errors="surrogateescape", newline="\n")
            read = f". ([ScriptBlock]::Create([IO.File]::ReadAllText('{self.inside(str(script))}')))"
            argv = [str(self._launcher.settings.runtime), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", read]
            with TemporaryFile() as source:
                source.write((request.stdin or "").encode("utf-8", "surrogateescape"))
                source.seek(0)
                running = box.commands.start(command, argv, {**box.environment, **values}, self.inside(self.home), source.fileno())
        except BaseException as error:
            with suppress(OSError):
                script.unlink(missing_ok=True)
            if isinstance(error, OSError):
                raise SandboxError(f"This command could not be started: {why(error)}.") from error
            raise
        running.then(lambda: script.unlink(missing_ok=True))
        return running

    def kill(self, command: str) -> None:
        self._box.commands.end(command)

    # --- the box
    def _box_again(self) -> Box:  # ty: ignore[invalid-method-override]
        self._box.opened = self._opened
        return self._box

    def _replace(self) -> None:
        """The old one goes first: the new one gets its folder, as Hermes has the names of files in it."""
        self._keeper.close()
        self._box = self._launcher.renew(self._box, self._opened, self._origin)  # ty: ignore[invalid-assignment, invalid-argument-type]
        self._keeper = self._new_keeper()
        self._outdated = self._stale_gate = False
        self._visited.clear()
        self.recreated = True

    def _new_keeper(self) -> Keeper:
        box = self._box

        def list_ids() -> frozenset[str] | None:
            with suppress(OSError):
                return box.commands.alive()
            return None

        return Keeper(list_ids=list_ids, end_pass=self._end_pass, look_at_broker=self._look_at_broker)
