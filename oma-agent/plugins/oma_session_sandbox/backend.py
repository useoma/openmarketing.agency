"""One session: its container, and every command that runs in it."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from secrets import token_hex
from pathlib import Path
from tempfile import TemporaryFile
from typing import IO, TYPE_CHECKING

from agent.secret_scope import load_env_file
from agent.terminal_env_provider import ProcessHandle, ScriptBackend, ShellScript
from hermes_cli.oma_broker.protocol import PASS_ENV
from plugins.oma_session_sandbox.broker import Opened, Pass, SessionGone
from plugins.oma_session_sandbox.container import GATE, HOME, Box, client_environment
from plugins.oma_session_sandbox.docker_cli import DockerError
from plugins.oma_session_sandbox.launcher import Launcher
from plugins.oma_session_sandbox.passes import COMMAND_ENV, LIST_IDS, Keeper, kill_script
from plugins.oma_session_sandbox.settings import SandboxError
from terminal_backends.session_origin import current_origin

if TYPE_CHECKING:
    from terminal_backends.session_origin import Origin

logger = logging.getLogger(__name__)

_WORDS = (PASS_ENV, COMMAND_ENV, "CAMOFOX_URL", "CAMOFOX_API_KEY")
_PART = 100_000  # Linux takes at most 128 KiB in one argument

# Hermes restores the exports of the session's earlier commands before each command, old passes among them. So the
# script first puts this command's own values aside, and ``prepare`` exports them again after that.
_KEEP = " ".join(f'__oma_{name}="${{{name}-}}"' for name in _WORDS)
_RESTORE = "; ".join(f'if [ -n "$__oma_{name}" ]; then export {name}="$__oma_{name}"; else unset {name}; fi'
                     for name in _WORDS)


class Command:
    """A running ``docker exec``. Ending the client alone would leave the command running, so ``kill`` ends both."""

    def __init__(self, client: subprocess.Popen[str], backend: SessionBackend, command: str) -> None:
        self._client, self._backend, self._command = client, backend, command
        self._reported = False
        self.stdin = self.stderr = None  # what looks for them is made for a ``Popen``

    @property
    def stdout(self) -> IO[str] | None:
        return self._client.stdout

    @property
    def pid(self) -> int:
        return self._client.pid

    @property
    def returncode(self) -> int | None:
        return self._client.returncode

    def poll(self) -> int | None:
        return self._report(self._client.poll())

    def wait(self, timeout: float | None = None) -> int:
        code = self._client.wait(timeout)
        self._report(code)
        return code

    def kill(self) -> None:
        self._backend.kill(self._command)
        self._client.kill()

    def _report(self, code: int | None) -> int | None:
        if code is not None and not self._reported:
            self._reported = True
            self._backend.ended()
        return code


class SessionBackend(ScriptBackend):
    home = HOME
    handle = Command
    camofox = f"http://{GATE}:8080/camofox"  # the broker's own way to the agent's browser, which takes the pass as its key

    def __init__(self, launcher: Launcher, origin: Origin, kind: str, *, fixed_origin: bool = False) -> None:
        self._launcher, self._origin, self._kind = launcher, origin, kind
        self._fixed_origin = fixed_origin
        self._lock = threading.RLock()
        self._closed = self._ready = False
        self._stale_gate = False  # it has the web token of a session that ended
        self._outdated = False  # the container has folders the agent may no longer have
        self._visited: set[str] = set()  # where commands of this container left their shell
        self.recreated = False  # the next command has to say that this is a new container
        self._slot = launcher.slot(card=origin.task_id is not None)
        try:
            self._opened: Opened = launcher.open(origin, kind)
            try:
                self._box = launcher.build(self._opened, origin)
            except BaseException:
                self._close_session()
                raise
        except BaseException:
            self._slot.release()
            raise
        self._keeper = self._new_keeper()

    # --- what the environment needs to know
    def start_folder(self, cwd: str) -> str:
        """Where the session works when its settings or its last command say *cwd*: there when a command went there or it is
        a folder of the agent, else in the card's workspace or the agent's work folder. The container also has the empty
        parents of its folders, such as the user's home, and a home of its own that ends with it."""
        with self._lock:
            self._need_container()  # a new one was never where the last one's commands went
            if cwd in self._visited:
                return cwd
        mounts = self._opened.mounts
        for path in (os.path.normpath(cwd), os.path.realpath(cwd)) if os.path.isabs(cwd) else ():
            if any(Path(path).is_relative_to(mount.path) for mount in mounts) and os.path.isdir(path):
                return path
        card = [mount.path for mount in mounts
                if mount.write and Path(mount.path).parts[-2:] == ("workspaces", self._origin.task_id)]
        return card[0] if card else mounts[0].path if mounts else self.home

    def visited(self, cwd: str) -> None:
        self._visited.add(cwd)

    def ready(self) -> None:
        """Hermes' own setup is done: from now on commands get passes."""
        self._ready = True

    def busy(self) -> bool:
        return self._keeper.busy()

    def exec_prefix(self, *, user: str | None = None, interactive: bool = True) -> list[str]:
        """For a program with open pipes. It gets no pass and nobody ends it but its caller."""
        with self._lock:
            self._need_container()
            return [self._launcher.docker.executable, "exec", "--workdir", HOME, *(["-i"] if interactive else []),
                    self._box.session]

    # --- ScriptBackend
    def prepare(self, command: str, cwd: str) -> str:
        return f"{_RESTORE}\n{command}"

    def start(self, request: ShellScript) -> ProcessHandle:
        command = token_hex(8)
        with self._lock:
            self._need_container()
            granted = self._pass()
            box = self._box
            values = {COMMAND_ENV: command}
            if granted is not None:
                values[PASS_ENV] = granted.token
                if self._has_camofox():
                    values |= {"CAMOFOX_URL": self.camofox, "CAMOFOX_API_KEY": granted.token}
            try:
                client = self._exec(box.session, request, values)
            except SandboxError:
                self._end_pass(granted.id if granted else None)
                raise
            except OSError as error:
                self._end_pass(granted.id if granted else None)
                raise SandboxError(f"Docker's command could not be started: {error.strerror}.") from error
            self._keeper.add(command, granted.id if granted else None, lambda: client.poll() is not None)
        return self.handle(client, self, command)

    def _exec(self, container: str, request: ShellScript, values: dict[str, str]) -> subprocess.Popen[str]:
        script = f"{_KEEP}\n{request.script}"
        shell = ["bash", *(["-l"] if request.login else []), "-c"]
        if len(script.encode("utf-8", "surrogateescape")) > _PART:
            parts = [script[at:at + _PART // 4] for at in range(0, len(script), _PART // 4)]
            shell += ["__oma_script=$(printf %s \"$@\"; echo x); set --; eval \"${__oma_script%x}\"", "bash", *parts]
        else:
            shell.append(script)
        argv = [self._launcher.docker.executable, "exec", "--workdir", HOME, *(["-i"] if request.stdin is not None else []),
                *(word for name in values for word in ("--env", name)), container, *shell]
        if request.stdin is None:
            return _popen(argv, subprocess.DEVNULL, values)
        with TemporaryFile() as source:
            source.write(request.stdin.encode("utf-8", "surrogateescape"))
            source.seek(0)
            return _popen(argv, source, values)

    def close(self) -> None:
        """End the session. Safe to repeat; when Docker fails, calling it again tries again."""
        with self._lock:
            if self._closed:
                return
            self._keeper.close()
            self._close_session()
            self._launcher.remove(self._box)
            self._slot.release()
            self._closed = True

    # --- commands
    def kill(self, command: str) -> None:
        """Doesn't wait, and goes on when this process ends right after."""
        try:
            subprocess.Popen(
                [self._launcher.docker.executable, "exec", self._box.session, "bash", "-c", kill_script(command)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)  # detached-spawn: ok — ends by itself after two seconds
        except (OSError, SandboxError) as error:
            logger.warning("A command in %s could not be stopped: %s", self._box.session, error)

    def ended(self) -> None:
        self._keeper.look()

    def _asks(self) -> Origin:
        """Who asks for the command that starts now. A chat's session may get another card than the one it began with."""
        return self._origin if self._fixed_origin else current_origin()

    def _pass(self) -> Pass | None:
        """A fresh pass, or None for Hermes' own housekeeping outside this session's profile."""
        if not self._ready:
            return None
        origin = self._asks()
        if origin.profile != self._origin.profile or not origin.chat_session_id:
            return None
        for _ in range(2):
            try:
                return self._launcher.broker.open_pass(self._opened.session, origin)
            except SessionGone:
                self._reopen()
        raise SandboxError("OMA's broker keeps ending this session, so it can't run commands. Restart OMA.")

    def _has_camofox(self) -> bool:
        """The broker decides by the same setting. Read for each command, as the owner may connect it at any time."""
        return self._kind != "collector" and bool(load_env_file(self._origin.home / ".env").get("CAMOFOX_URL", "").strip())

    def _end_pass(self, pass_id: str | None) -> None:
        if pass_id is None:
            return
        try:
            self._launcher.broker.close_pass(pass_id)
        except SandboxError:
            logger.debug("a pass outlived its command: the broker is down, which ends it too")

    def _reopen(self) -> None:
        """The broker restarted. The container stays, unless it has folders the agent may no longer have. The gate is
        replaced, because the session has a new web token."""
        self._open_again()
        if self._outdated:
            self._replace()
        else:
            self._renew_gate(self._box_again())

    def _box_again(self) -> Box:
        """The same container, with what the broker says now."""
        return Box(self._box.name, self._opened)

    def _open_again(self) -> None:
        before = self._opened
        self._opened = self._launcher.open(self._origin, self._kind)
        now = {(mount.path, mount.write) for mount in self._opened.mounts}
        self._outdated = self._outdated or any((mount.path, mount.write) not in now for mount in before.mounts)

    def _look_at_broker(self) -> None:
        """While something runs: a program left running needs the web again after the broker restarted, without waiting for
        the session's next command. This never ends a program: only that next command replaces an outdated container."""
        with self._lock:
            try:
                if self._closed or self._launcher.broker.knows(self._opened.session):
                    return
                self._open_again()
                self._renew_gate(self._box_again())
            except SandboxError as error:
                logger.debug("A session waits for the broker: %s", error)

    # --- container
    def _need_container(self) -> None:
        if self._closed:
            raise SandboxError("This session's container was removed. The next command gets a new one.")
        if self._outdated:
            self._replace()
            return
        session, gate = self._launcher.builder.running(self._box)  # before every command: a look is cheaper than a lost one
        if not session:
            self._replace()
        elif not gate or self._stale_gate:
            self._renew_gate(self._box)

    def _renew_gate(self, box: Box) -> None:
        self._box, self._stale_gate = box, True  # until the new one works
        self._launcher.builder.renew_gate(box, self._origin)
        self._stale_gate = False

    def _replace(self) -> None:
        self._keeper.close()
        old = self._box
        self._box = self._launcher.build(self._opened, self._origin)
        self._keeper = self._new_keeper()
        self._outdated = self._stale_gate = False
        self._visited.clear()
        self.recreated = True
        try:
            self._launcher.remove(old)
        except SandboxError as error:
            logger.warning("An old session container is still there: %s", error)

    def _new_keeper(self) -> Keeper:
        box = self._box

        def list_ids() -> frozenset[str] | None:
            try:
                answer = self._launcher.docker.run("exec", box.session, "bash", "-c", LIST_IDS)
            except DockerError as error:
                return frozenset() if error.gone else None
            except SandboxError:
                return None
            return frozenset(line.partition("=")[2] for line in answer.splitlines())

        return Keeper(list_ids=list_ids, end_pass=self._end_pass, look_at_broker=self._look_at_broker)

    def _close_session(self) -> None:
        try:
            self._launcher.broker.close_session(self._opened.session)
        except SandboxError:
            logger.debug("the broker is down, so its sessions ended already")


def _popen(argv: list[str], source: IO[bytes] | int, values: dict[str, str]) -> subprocess.Popen[str]:
    return subprocess.Popen(argv, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", env=client_environment(values))
