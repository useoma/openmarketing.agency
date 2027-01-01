"""Runs an agent's saved code in a short-lived session container: cron scripts, collectors and activity watchers.

Only the launcher in an agent process may use Docker. The broker and the commands it runs can't, and the Console's
workspace service has no launcher either. So the gateway, which has one, does this work for all of them:

- ``start()`` in the gateway listens on ``$OMA_BROKER_DIR/jobs.sock``. No container can see that folder; a gate gets only
  ``gate/`` in it.
- ``container(child, profile)`` is what collectors and watchers use, in any process. It names an agent and one of two
  programs (``CHILDREN``). The gateway chooses everything else: a container of kind ``collector`` has no web, no folders
  and no keys. So a broker that was taken over still can't start a program, a mount or an image of its choice.
- ``run_script(...)`` runs a cron script in a container of its own, of kind ``schedule``. Schedules already run in an agent
  process, so this uses the launcher directly.

On the socket, one HTTP request per connection::

    POST /v1/containers {"child","profile"}               a line {"container": id}; closing the connection removes it
    POST /v1/runs {"container","payload","seconds"}       {"stdout","stderr","late"}
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
import contextvars
from dataclasses import dataclass
import http.client
from importlib.resources import files
import json
import logging
import os
from pathlib import Path
import ntpath
from secrets import token_hex
import shlex
from threading import BoundedSemaphore, Event, Lock, Thread
from typing import Any

from hermes_cli.oma_broker import local_socket
from hermes_cli.oma_broker.http_common import Connection, Gone, HttpError, fields, json_object
from hermes_cli.oma_broker.protocol import BACKEND, ENV_RUN_DIR, Kind
from hermes_cli.oma_files import fcntl, files as folder_files
from terminal_backends import sandbox_required
from terminal_backends.environment import EnvironmentConnectionError
from terminal_backends.powershell import quote
from terminal_backends.sandbox_files import SandboxFiles, files_of

logger = logging.getLogger(__name__)

JOBS_SOCKET = "jobs.sock"
CAMPAIGNS = "hermes_cli.oma_campaigns"
CHILDREN = {"collector": ("collector_child",), "watcher": ("collector_child", "watcher_child")}  # the last one runs
MAX_CONTAINERS = 2  # at once, so scheduled work never takes every place that chats need
MAX_CONNECTIONS = 64
MAX_REQUEST = 32 * 1024 * 1024
MAX_OUTPUT = 1024 * 1024 + 1  # a child's; collectors and watchers have lower limits of their own
MAX_SCRIPT_OUTPUT = 4 * 1024 * 1024
_OPEN_SECONDS = 900.0  # waiting for a place included
_ANSWER_SECONDS = 60.0  # more than the run itself may take
_LOOK = 0.2

# Gives the shipped child programs the module names they import. The container has none of OMA's code.
_BOOT = """
import io, json, sys, types
job = json.load(sys.stdin)
for name in ("hermes_cli", "hermes_cli.oma_campaigns", "hermes_cli.oma_campaigns.collectors"):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__path__ = []
for name, values in job["lists"].items():
    setattr(sys.modules["hermes_cli.oma_campaigns.collectors"], name, frozenset(values))
for name, source in job["modules"]:
    module = sys.modules[name] = types.ModuleType(name)
    exec(compile(source, name, "exec"), module.__dict__)
sys.stdin = io.StringIO(job["payload"])
sys.exit(module.main())
"""


class JobError(OSError):
    """The code didn't run, or not to its end, and the code isn't the reason. The text is for the agent and the owner."""


class Cancelled(Exception):
    """The caller stopped a script."""


@dataclass(frozen=True, slots=True)
class Ran:
    stdout: str
    stderr: str
    code: int = 0
    late: bool = False  # stopped at its time limit


# ---------------------------------------------------------------------------- containers, in an agent process

def _open(profile: str, home: Path, kind: Kind, *, cwd: str = "", seconds: int = 120) -> Any:
    from hermes_cli.plugins import discover_plugins
    from terminal_backends.config import _get_plugin_env_provider
    from terminal_backends.session_origin import Origin

    discover_plugins()
    provider = _get_plugin_env_provider(BACKEND)
    job = f"{kind}-{token_hex(8)}"
    try:
        sandbox_required.check_provider(provider)
        return provider.create_environment(cwd=cwd, timeout=seconds, task_id=job, kind=kind,
                                           origin=Origin(profile, home, job, "schedule"))
    except (EnvironmentConnectionError, sandbox_required.SandboxRequired) as error:
        raise _plain(error) from error


def _plain(error: Exception) -> JobError:
    return JobError(getattr(error, "reason", None) or str(error))


def _close(env: Any) -> None:
    try:
        env.cleanup()
    except EnvironmentConnectionError as error:  # the launcher's next cleanup tries again
        logger.warning("A job's container is still there: %s", _plain(error))


def _execute(env: Any, command: str, stdin: str, seconds: int) -> dict[str, Any]:
    try:
        return env.execute(command, stdin_data=stdin, timeout=seconds, rewrite_compound_background=False)
    except EnvironmentConnectionError as error:
        raise _plain(error) from error


def _run_file(env: Any, files: SandboxFiles, program: str, name: str, source: str, args: Sequence[str], stdin: str,
              seconds: int, most: int) -> Ran:
    """Run a file with *program* where commands are PowerShell. What it prints goes to two files: on the way here it would become one text."""
    folder = ntpath.join(env.get_temp_dir(), f"job-{token_hex(8)}")
    file, out, err, code = (ntpath.join(folder, part) for part in (name, ".out", ".err", ".code"))
    try:
        try:
            files.write(file, source.encode("utf-8", "surrogateescape"))
            done = _execute(env, f"& {program} {' '.join(map(quote, [file, *args]))} > {quote(out)} 2> {quote(err)}\n"
                                 f"[IO.File]::WriteAllText({quote(code)}, $(if ($?) {{ 0 }} elseif ($LASTEXITCODE) {{ $LASTEXITCODE }} else {{ 1 }}))",
                            stdin, seconds)
            late = bool(done.get("hermes_timed_out"))
            printed = [files.read(path, most=most).decode("utf-8", "replace").replace("\r\n", "\n") for path in (out, err)]
            return Ran(*printed, 124 if late else int(files.read(code)), late=late)
        finally:
            with suppress(OSError):  # a program that it left running may hold them; they go with the container
                files.delete(folder, tree=True)
    except OSError as error:
        raise JobError("The container stopped before this code had run to its end. Try again.") from error


def _run_child(env: Any, child: str, payload: str, seconds: int) -> Ran:
    from hermes_cli.oma_campaigns.collectors import ALLOWED_IMPORTS, BLOCKED_NAMES

    modules = [(f"{CAMPAIGNS}.{name}", files(CAMPAIGNS).joinpath(f"{name}.py").read_text(encoding="utf-8-sig"))
               for name in CHILDREN[child]]
    job = {"modules": modules, "payload": payload,
           "lists": {"ALLOWED_IMPORTS": sorted(ALLOWED_IMPORTS), "BLOCKED_NAMES": sorted(BLOCKED_NAMES)}}
    if (sandbox := files_of(env)) is not None:
        return _run_file(env, sandbox, "python -X utf8 -I", "child.py", _BOOT, (), json.dumps(job), seconds, MAX_OUTPUT)
    mark = f"--{token_hex(16)}--"
    command = (f"e=$(mktemp) && {{ python3 -I -c {shlex.quote(_BOOT)} 2> \"$e\" | head -c {MAX_OUTPUT}; "
               f"printf %s {mark}; tail -c 4000 \"$e\"; rm -f \"$e\"; }}")
    done = _execute(env, command, json.dumps(job), seconds)
    stdout, ended, stderr = done["output"].partition(mark)
    if not ended and not done.get("hermes_timed_out"):
        raise JobError("The container stopped before this code had run to its end. Try again.")
    return Ran(stdout, stderr, late=not ended)


def run_script(profile: str, home: Path, name: str, source: str, *, seconds: int, cwd: str | None = None,
               args: Sequence[str] = (), cancelled: Callable[[], bool] = lambda: False) -> Ran:
    """Run one script of *profile* in a fresh container with that agent's folders, and remove it with all it started.
    It begins in *cwd*, else in the agent's work folder. Raises ``Cancelled`` or ``JobError``."""
    folder = os.path.realpath(cwd) if cwd else ""
    env = _open(profile, home, "schedule", cwd=folder, seconds=seconds)
    try:
        if folder and os.path.normcase(env.cwd) != os.path.normcase(folder):
            raise JobError(f"The container of this agent's schedules doesn't have the folder {cwd}. Use its work folder.")
        bash = name.lower().endswith((".sh", ".bash"))
        if (sandbox := files_of(env)) is not None:
            if bash:
                raise JobError(f"{name} is a Bash script, and there is no Bash on Windows. Write it in PowerShell (.ps1) or Python (.py).")
            program = '"$PSHOME/pwsh.exe" -NoProfile -NonInteractive -File' if name.lower().endswith(".ps1") else "python"
            return _until(env, lambda: _run_file(env, sandbox, program, name, source, args, "", seconds, MAX_SCRIPT_OUTPUT), cancelled)
        mark, file = f"--{token_hex(16)}--", f'"$d"/{shlex.quote(name)}'
        program = "bash" if bash else "python3"
        command = (f'd=$(mktemp -d) && cat > {file} && {{ {program} {file} {shlex.join(args)} '
                   f'< /dev/null > "$d/.out" 2> "$d/.err"; code=$?; head -c {MAX_SCRIPT_OUTPUT} "$d/.out"; '
                   f'printf %s {mark}; head -c {MAX_SCRIPT_OUTPUT} "$d/.err"; printf %s {mark}$code; }}')
        done = _until(env, lambda: _execute(env, command, source, seconds), cancelled)
        parts = done["output"].split(mark)
        if len(parts) == 3:
            return Ran(parts[0], parts[1], int(parts[2].split()[0]))
        if done.get("hermes_timed_out"):
            return Ran("", "", 124, late=True)
        raise JobError("The script's container stopped before the script ended.")
    finally:
        _close(env)


def _until(env: Any, work: Callable[[], Any], cancelled: Callable[[], bool]) -> Any:
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="oma-job") as pool:
        running = pool.submit(contextvars.copy_context().run, work)
        while not running.done():
            if cancelled():
                _close(env)  # ends the script and everything it started, and with it the thread
                raise Cancelled
            try:
                running.exception(_LOOK)
            except TimeoutError:
                continue
        return running.result()


# ---------------------------------------------------------------------------- the gateway's side

class JobServer:
    """Listens until ``stop``. A gateway that takes over from another one waits until that one has let go."""

    def __init__(self, directory: Path, *, root: Path | None = None) -> None:
        from hermes_constants import get_default_hermes_root

        self._directory, self._root = directory, (root or get_default_hermes_root()).resolve()
        self._stopping, self.listening = Event(), Event()
        self._places, self._lock = BoundedSemaphore(MAX_CONTAINERS), Lock()
        self._open: dict[str, tuple[Any, str]] = {}
        self._connections = 0
        self._key: str | None = None  # Windows only: see local_socket.py
        self._thread = Thread(target=self._listen, name="oma-jobs", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Stop listening and remove the containers. Safe to call twice."""
        self._stopping.set()
        self._thread.join(5)
        with self._lock:
            left = [env for env, _ in self._open.values()]
            self._open.clear()
        for env in left:
            _close(env)

    def _listen(self) -> None:
        from hermes_cli.oma_broker.server import BrokerError, _unix_listener, private_directory

        path, lock, sock = self._directory / JOBS_SOCKET, None, None
        try:
            private_directory(self._directory)
            flags = os.O_RDWR | os.O_CREAT | folder_files.O_NOFOLLOW | folder_files.O_CLOEXEC
            lock = folder_files.open(self._directory / "jobs.lock", flags, 0o600)
            while not _take(lock):
                if self._stopping.wait(1):
                    return
            if local_socket.WINDOWS:
                sock, self._key = local_socket.listen_with_key(path)
            else:
                sock = _unix_listener(path)
            sock.settimeout(0.5)
            self.listening.set()
            while not self._stopping.is_set():
                try:
                    accepted, _ = sock.accept()
                except TimeoutError:
                    continue
                Thread(target=self._serve, args=(Connection(accepted),), name="oma-job-request", daemon=True).start()
        except (BrokerError, OSError):
            logger.exception("Collectors and watchers can't run: the gateway can't listen for them")
        finally:
            if sock is not None:
                sock.close()
                path.unlink(missing_ok=True)
            if lock is not None:
                os.close(lock)

    def _serve(self, connection: Connection) -> None:
        from hermes_cli.oma_broker.sessions import SessionError

        with self._lock:
            self._connections += 1
            busy = self._connections > MAX_CONNECTIONS
        try:
            if busy:
                raise HttpError(503, "Too many collectors and watchers run at once. Try again in a minute.")
            self._answer(connection)
        except Gone:
            pass
        except (HttpError, SessionError) as error:
            _refuse(connection, error.status, str(error))
        except JobError as error:
            _refuse(connection, 503, str(error))
        except Exception:
            logger.exception("A job request failed")
            _refuse(connection, 500, "OMA couldn't run this code. The owner can find the reason in OMA's logs.")
        finally:
            with self._lock:
                self._connections -= 1
            connection.close()

    def _answer(self, connection: Connection) -> None:
        from hermes_cli.gateway_runtime_discovery import socket_peer_uid

        uid = socket_peer_uid(connection.sock)
        if uid is not None and uid != os.getuid():  # windows-footgun: ok — Unix sockets only
            raise HttpError(403, "Only OMA itself may use this socket.")
        head = connection.read_head()
        if not local_socket.allowed(head.headers, self._key):
            raise HttpError(403, "Only OMA itself may use this socket.")
        value = json_object(connection.read_body(head, MAX_REQUEST))
        if (head.method, head.path) == ("POST", "/v1/containers"):
            self._hold(connection, value)
        elif (head.method, head.path) == ("POST", "/v1/runs"):
            self._run(connection, value)
        else:
            raise HttpError(404, "There is nothing at this address.")

    def _hold(self, connection: Connection, value: dict) -> None:
        """Keep a container for as long as the caller keeps this connection open."""
        from hermes_cli.oma_broker.sessions import identify

        child = fields(value, {"child", "profile"})["child"]
        if child not in CHILDREN:
            raise HttpError(400, "Only collectors and watchers run here.")
        who = identify(self._root, value["profile"])
        while not self._places.acquire(timeout=_LOOK):
            self._check(connection)
        try:
            env, key = _open(who.profile, who.home, "collector"), token_hex(16)
            with self._lock:
                self._open[key] = env, child
            try:
                self._check(connection)
                connection.start(200, {"Content-Type": "application/x-ndjson"})
                connection.piece(json.dumps({"container": key}).encode() + b"\n")
                while True:
                    self._check(connection)
                    self._stopping.wait(_LOOK)
            finally:
                with self._lock:
                    self._open.pop(key, None)
                _close(env)
        finally:
            self._places.release()

    def _check(self, connection: Connection) -> None:
        if self._stopping.is_set() or connection.left():
            raise Gone

    def _run(self, connection: Connection, value: dict) -> None:
        fields(value, {"container", "payload", "seconds"})
        key, payload, seconds = value["container"], value["payload"], value["seconds"]
        if not isinstance(key, str) or not isinstance(payload, str) or type(seconds) is not int or not 0 < seconds <= 600:
            raise HttpError(400, "The request isn't a run.")
        with self._lock:
            found = self._open.get(key)
        if found is None:
            raise HttpError(404, "This container has ended.")
        ran = _run_child(*found, payload, seconds)
        connection.send_json(200, {"stdout": ran.stdout, "stderr": ran.stderr, "late": ran.late})


def _take(lock: int) -> bool:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _refuse(connection: Connection, status: int, message: str) -> None:
    if not connection.answered:
        try:
            connection.send_json(status, {"error": message})
        except Gone:
            pass


def start() -> JobServer | None:
    """For the gateway, once per process: run collectors and watchers for every OMA process. None with the switch off."""
    directory = os.environ.get(ENV_RUN_DIR)
    if not sandbox_required.required() or not directory:
        return None
    server = JobServer(Path(directory))
    server.start()
    return server


# ---------------------------------------------------------------------------- the side that asks

class _Client(http.client.HTTPConnection):
    def __init__(self, seconds: float) -> None:
        super().__init__("localhost", timeout=seconds)
        self._extra: dict[str, str] = {}
        self._answer: http.client.HTTPResponse | None = None  # the connection lasts as long as this does

    def connect(self) -> None:
        place = local_socket.Client(Path(os.environ.get(ENV_RUN_DIR) or "/nonexistent") / JOBS_SOCKET, self.timeout)
        self.sock, self._extra = place.sock, place.headers

    def ask(self, path: str, value: dict[str, Any]) -> dict[str, Any]:
        """The first line of the answer. The connection stays open."""
        try:
            self.connect()
            self.request("POST", path, json.dumps(value).encode(), {"Content-Type": "application/json", **self._extra})
            self._answer = response = self.getresponse()
            answer = json.loads(response.readline())
        except (ConnectionRefusedError, FileNotFoundError):
            raise JobError("OMA's gateway isn't running, so collectors and watchers can't run. It normally comes back by "
                           "itself; if not, restart OMA.") from None
        except (OSError, ValueError, http.client.HTTPException):
            raise JobError("OMA's gateway stopped before this code had run to its end. Try again.") from None
        if response.status != 200:
            raise JobError(str(answer.get("error") or "OMA couldn't run this code."))
        return answer

    def close(self) -> None:
        super().close()
        if self._answer is not None:
            self._answer.close()


class Container:
    """One agent's container. Several threads may run something in it at once."""

    def __init__(self, key: str) -> None:
        self._key = key

    def run(self, payload: str, seconds: int) -> Ran:
        client = _Client(seconds + _ANSWER_SECONDS)
        try:
            answer = client.ask("/v1/runs", {"container": self._key, "payload": payload, "seconds": seconds})
        finally:
            client.close()
        return Ran(answer["stdout"], answer["stderr"], late=answer["late"])


@contextmanager
def container(child: str, profile: Path) -> Iterator[Container]:
    """A container for the runs of one command, removed when the body ends or this process does."""
    client = _Client(_OPEN_SECONDS)
    try:
        yield Container(client.ask("/v1/containers", {"child": child, "profile": profile.name})["container"])
    finally:
        client.close()
