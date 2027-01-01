"""The broker's process: the control socket for the launcher and the gate listener for session containers.

``serve()`` runs both, with the web proxy beside them, until SIGTERM. Every part a request ends up in is imported when it
is first used::

    table.run(caller, request) -> Iterator[Event]                          POST /v1/run
    connectors.call(caller, body) -> dict                                  POST /v1/connector
    camofox.handle(caller, method, path, headers, body)                    /camofox/*: *path* starts after the prefix and
        -> (status, headers, iterator of bytes)                            has the query; *headers* hold no pass
    webproxy.serve(sockets, session_for_web_token, app_addresses=...)      gate/proxy.sock and its loopback port
    approvals.pending() -> list, approvals.decide(id, approved) -> dict    /v1/approvals, control socket only

Camofox, the agents' browser, gets the web proxy and nothing else. While the sandbox is on, ``oma`` makes the folder
``camofox/`` beside the broker's and gives it to the browser's gate (``oma-cli/src/camofox-gate.ts``). The broker puts a
socket of the proxy there, and ``access.json``: ``{"token", "port"}``, the token of this run and the proxy's loopback port
where a socket can't be mounted.

A command is stopped by closing its generator, which happens as soon as it yields: when the caller's connection closes,
its pass or session ends, or the broker stops. So a handler that waits for something must yield an empty ``Output`` every
second or so. A caller that closes only its sending side counts as gone.
"""

from __future__ import annotations

from base64 import b64decode, b64encode
import binascii
from collections import OrderedDict, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from errno import EMFILE, ENFILE
from hmac import compare_digest
import json
import logging
import os
from pathlib import Path
import re
from secrets import token_hex
import signal
import socket
import stat
import struct
import sys
from threading import Event as Flag, Lock, Thread
import time
from urllib.parse import unquote

from hermes_cli.oma_broker import audit
from hermes_cli.oma_broker import local_socket
from hermes_cli.oma_broker.http_common import Connection, Gone, Head, HttpError, fields, json_object
from hermes_cli.oma_broker.protocol import (
    CAMOFOX_PREFIX, CONTROL_SOCKET, ENV_GATE_PORT, ENV_PROXY_PORT, ENV_RUN_DIR, GATE_SOCKET, MAX_OUTPUT, MAX_REQUEST,
    PROXY_SOCKET, RUN_PATH, Caller, Event, Exec, Exit, FilePart, Need, Output, Refused, Request, Session, WriteFile,
)
from hermes_cli.oma_broker.sessions import SessionError, SessionStore
from hermes_cli.oma_broker.stdin_use import STDIN, Unread
from hermes_cli.oma_files import fcntl, files as folder_files, is_private

logger = logging.getLogger(__name__)

CONNECTOR_PATH = "/v1/connector"
CAMOFOX_FOLDER, CAMOFOX_ACCESS = "camofox", "access.json"
SESSION_REQUESTS = 32  # at once, per session
WAITING = 128  # connections that haven't shown a valid pass yet; the oldest makes room
CONTROL_CONNECTIONS = 128
RUN_SECONDS = 2 * 3600.0  # the last resort: each command has a shorter limit of its own
STOP_SECONDS = 12.0
SWEEP_SECONDS = 30.0
# On Windows a signal doesn't wake a thread that waits, so it looks this often whether it should stop.
LOOK_SECONDS = 0.5 if local_socket.WINDOWS else SWEEP_SECONDS
SMALL = 1024 * 1024  # requests up to this size don't count towards the memory limits
MEMORY = 4 * MAX_REQUEST  # large requests at once, all sessions; one session may hold MAX_REQUEST
MAX_CONTROL, MAX_CONNECTOR, MAX_CAMOFOX = 64 * 1024, 1024 * 1024, 64 * 1024 * 1024
MAX_ARGUMENTS, MAX_ARGUMENT_BYTES, MAX_FILES, MAX_PATH = 1000, 1024 * 1024, 10_000, 4096
_PIECE = 48 * 1024  # a multiple of 3, so each piece is whole base64
_SOCKET_PATH = 103 if sys.platform == "darwin" else 107
_APPROVAL = re.compile(r"/v1/approvals/([A-Za-z0-9_-]{1,64})")
_ENDED = "\nOMA stopped this command.\n"


class BrokerError(Exception):
    """Why the broker can't start."""


@dataclass(slots=True, eq=False)
class _Running:
    caller: Caller
    stop: Flag = field(default_factory=Flag)


# ---------------------------------------------------------------------------- reading a command

def _text(value: object, limit: int = MAX_PATH) -> str:
    if isinstance(value, str) and "\0" not in value:
        try:
            if len(value.encode("utf-8", "surrogateescape")) <= limit:
                return value
        except UnicodeEncodeError:
            pass
    raise HttpError(400, "The request has a text that is too long or has characters that can't be used.")


def _bytes(value: object) -> bytes:
    if isinstance(value, str):
        try:
            return b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            pass
    raise HttpError(400, "The request has a file or input that isn't base64.")


def _part(value: object) -> FilePart:
    if isinstance(value, dict) and len(value) == 1:
        if "b64" in value:
            return FilePart(data=_bytes(value["b64"]))
        if value.get("missing") is True:
            return FilePart(missing=True)
        if isinstance(entries := value.get("entries"), dict):
            if len(entries) > MAX_FILES:
                raise HttpError(413, f"A folder may have up to {MAX_FILES} files.")
            for name in entries:
                if any(part in ("", ".", "..") for part in _text(name).split("/")):
                    raise HttpError(400, "A folder has a file name that can't be used.")
            return FilePart(entries={name: _bytes(data) for name, data in entries.items()})
    raise HttpError(400, "The request has a file that can't be read.")


def parse_run(body: bytes) -> Request:
    """The command in the body of ``POST /v1/run``."""
    value = fields(json_object(body), {"program", "argv", "cwd"}, {"stdin_b64", "files"})
    argv, files, cwd = value["argv"], value.get("files", {}), _text(value["cwd"])
    if value["program"] not in ("hermes", "oma"):
        raise HttpError(400, "The program is hermes or oma.")
    if not isinstance(argv, list) or not isinstance(files, dict) or not (cwd.startswith("/") or os.path.isabs(cwd)):
        raise HttpError(400, "The request isn't a command.")
    if len(argv) > MAX_ARGUMENTS or len(files) > MAX_FILES:
        raise HttpError(413, "The command has too many arguments or files.")
    left = MAX_ARGUMENT_BYTES
    for token in argv:
        left -= len(_text(token, max(left, 0)).encode("utf-8", "surrogateescape"))
    parts = {_text(path): _part(part) for path, part in files.items()}
    if "stdin_b64" in value:
        stdin = _bytes(value["stdin_b64"])
    else:
        stdin = (parts[STDIN].data or b"") if STDIN in parts else Unread()
    return Request(program=value["program"], argv=tuple(argv), cwd=cwd, stdin=stdin, files=parts)


def _b64(data: bytes) -> str:
    return b64encode(data).decode("ascii")


def event_lines(event: Event) -> Iterator[bytes]:
    """*event* as the JSON lines the stand-in reads. Long output becomes several lines."""
    if isinstance(event, Output):
        found: Iterable[dict] = ({event.stream: _b64(event.data[at:at + _PIECE])} for at in range(0, len(event.data), _PIECE))
    elif isinstance(event, WriteFile):
        found = ({"write": {"path": event.path, "b64": _b64(event.data), "mode": event.mode}},)
    elif isinstance(event, Need):
        found = ({"need": list(event.paths)},)
    elif isinstance(event, Exec):
        found = ({"exec": {"argv": list(event.argv), "env": dict(event.env), "mask": list(event.mask)}},)
    else:
        found = ({"exit": event.code},)
    return (json.dumps(line, separators=(",", ":")).encode() + b"\n" for line in found)


# ---------------------------------------------------------------------------- sockets

def private_directory(path: Path) -> Path:
    """*path* as a real folder only this account can use, made when it is missing."""
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise BrokerError(f"Can't make the broker's folder {path}: {error.strerror}.") from None
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.is_junction() or not is_private(info):
        raise BrokerError(f"{path} must be a real folder of this account with mode 0700.")
    return path


def _unix_listener(path: Path) -> socket.socket:
    if len(os.fsencode(path)) > _SOCKET_PATH:
        raise BrokerError(f"The path {path} is too long for a socket. Use a shorter {ENV_RUN_DIR}.")
    if os.path.lexists(path):  # Left by a broker that was killed: the lock says that none runs now.
        if not stat.S_ISSOCK(path.lstat().st_mode):
            raise BrokerError(f"{path} isn't a socket.")
        path.unlink()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.bind(str(path))
    path.chmod(0o600)
    sock.listen(128)
    return sock


def _loopback_listener(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # On Windows this very option would let another program listen on the same port.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if local_socket.WINDOWS else socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError as error:
        sock.close()
        raise BrokerError(f"Port {port} can't be used: {error.strerror}.") from None
    sock.listen(128)
    return sock


def _peer_pid(sock: socket.socket) -> int | None:
    """The process on the other end of a Unix socket, where the system tells."""
    try:
        if sys.platform == "linux":
            return struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0] or None
        if sys.platform == "darwin":
            return sock.getsockopt(0, 2) or None  # SOL_LOCAL, LOCAL_PEERPID
    except OSError:
        pass
    return None


def _app_addresses() -> Iterable:
    try:
        from hermes_cli.oma_broker import host_client
        return host_client.app_addresses()
    except (ImportError, AttributeError):
        return ()


# ---------------------------------------------------------------------------- the server

class Broker:
    """Both listeners and everything they share. ``start`` it once, then ``stop`` it."""

    def __init__(self, directory: Path, *, root: Path | None = None, gate_port: int | None = None,
                 proxy_port: int | None = None, camofox: Path | None = None) -> None:
        self.directory, self.gate_port, self.proxy_port = directory, gate_port, proxy_port
        self.camofox, self._camofox_token = camofox, token_hex(32)
        self.store = SessionStore(root, ended=self._ended)
        self._lock = Lock()
        self._stopping = Flag()
        self._listeners: list[socket.socket] = []
        self._threads: list[Thread] = []
        self._paths: list[Path] = []
        self._waiting: OrderedDict[Connection, None] = OrderedDict()
        self._control = 0
        self._running: set[_Running] = set()
        self._requests: defaultdict[str, int] = defaultdict(int)
        self._held: defaultdict[str, int] = defaultdict(int)
        self._refused, self._refused_at = 0, float("-inf")
        self._proxy = None
        self._lock_fd: int | None = None
        self._control_key: str | None = None  # Windows only: see local_socket.py

    # ------------------------------------------------------------------------ start and stop

    def start(self) -> None:
        private_directory(self.directory)
        self._take_lock()
        try:
            gate = private_directory(self.directory / Path(GATE_SOCKET).parent)
            audit.configure(self.directory)
            self._remove_leftovers()
            if not local_socket.WINDOWS:
                self._listen(self._bind(self.directory / GATE_SOCKET), self._gate_connection)
            if self.gate_port is not None:
                self._listen(_loopback_listener(self.gate_port), self._gate_connection)
            self._start_proxy(gate)
            # Last, because an answer on the control socket means that everything is ready.
            self._listen(self._bind_control(self.directory / CONTROL_SOCKET), self._control_connection)
        except BaseException:
            self.stop()
            raise
        audit.event("broker started")

    def _take_lock(self) -> None:
        flags = os.O_RDWR | os.O_CREAT | folder_files.O_NOFOLLOW | folder_files.O_CLOEXEC
        fd = folder_files.open(self.directory / "broker.lock", flags, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise BrokerError("Another broker already runs here.") from None
        self._lock_fd = fd

    @staticmethod
    def _remove_leftovers() -> None:
        try:
            from hermes_cli.oma_broker.runner import remove_leftovers
        except ImportError:
            return
        remove_leftovers()

    def _bind(self, path: Path) -> socket.socket:
        sock = _unix_listener(path)
        self._paths.append(path)
        return sock

    def _bind_control(self, path: Path) -> socket.socket:
        if not local_socket.WINDOWS:
            return self._bind(path)
        sock, self._control_key = local_socket.listen_with_key(path)
        self._paths.append(path)
        return sock

    def _listen(self, sock: socket.socket, serve: Callable[[Connection], None]) -> None:
        self._listeners.append(sock)
        thread = Thread(target=self._accept, args=(sock, serve), name="oma-broker-accept", daemon=True)
        self._threads.append(thread)
        thread.start()

    def _start_proxy(self, gate: Path) -> None:
        try:
            from hermes_cli.oma_broker import webproxy
        except ImportError:
            logger.error("The web proxy is missing: sessions have no web access")
            return
        # Without Unix sockets the proxy's port, which is always there then, is the only way to it.
        sockets = [] if local_socket.WINDOWS else [self._bind(gate / Path(PROXY_SOCKET).name)]
        if self.camofox is not None and not local_socket.WINDOWS:
            sockets.append(self._bind(private_directory(self.camofox) / Path(PROXY_SOCKET).name))
        if self.proxy_port is not None:
            sockets.append(_loopback_listener(self.proxy_port))
        self._proxy = webproxy.serve(sockets, self._web_session, app_addresses=_app_addresses)
        if self.camofox is not None:
            self._give_camofox_access(self.camofox / CAMOFOX_ACCESS)

    def _web_session(self, token: object) -> Session | None:
        if self.camofox is not None and isinstance(token, str) and compare_digest(token.encode(), self._camofox_token.encode()):
            from hermes_cli.oma_broker.webproxy import BROWSER

            return BROWSER
        return self.store.session_for_web_token(token)

    def _give_camofox_access(self, path: Path) -> None:
        """Replaced as a whole: the browser's gate reads it for every connection, and it outlives this process."""
        stage = path.with_suffix(".new")
        stage.unlink(missing_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | folder_files.O_NOFOLLOW
        with open(folder_files.open(stage, flags, 0o600), "w", encoding="ascii") as file:
            json.dump({"token": self._camofox_token, "port": self.proxy_port}, file)
        folder_files.replace(stage, path)
        self._paths.append(path)

    def stop(self) -> None:
        """Stop listening, end every session and command, and remove the sockets. Safe to call twice."""
        self._stopping.set()
        for sock in self._listeners:
            sock.close()
        for thread in self._threads:
            thread.join(2)
        self.store.close_all()
        if self._proxy is not None:
            self._proxy.close()
        ends = time.monotonic() + STOP_SECONDS
        while self._running and time.monotonic() < ends:
            time.sleep(0.05)
        for path in self._paths:
            path.unlink(missing_ok=True)
        if self._lock_fd is not None:
            audit.event("broker stopped")
            os.close(self._lock_fd)
        self._listeners, self._threads, self._paths, self._lock_fd = [], [], [], None

    def close_session(self, session_id: str) -> bool:
        ended = self.store.close(session_id)
        if ended:
            self._session_ended(session_id)
        return ended

    def sweep(self) -> None:
        for session_id in self.store.sweep():
            self._session_ended(session_id)

    def _session_ended(self, session_id: str) -> None:
        if self._proxy is not None:
            self._proxy.end_session(session_id)
        audit.event("session ended", session=session_id)

    def _ended(self, passes: frozenset[str]) -> None:
        with self._lock:
            for running in self._running:
                if running.caller.pass_id in passes:
                    running.stop.set()

    # ------------------------------------------------------------------------ connections

    def _accept(self, listener: socket.socket, serve: Callable[[Connection], None]) -> None:
        listener.settimeout(0.5)
        while not self._stopping.is_set():
            try:
                sock, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError as error:
                if self._stopping.is_set():
                    return
                if error.errno in (EMFILE, ENFILE):
                    logger.error("The broker has too many files open")
                    self._stopping.wait(0.2)
                continue
            connection = Connection(sock)
            try:
                Thread(target=self._serve, args=(connection, serve), name="oma-broker-request", daemon=True).start()
            except RuntimeError:  # no more threads
                sock.close()

    def _serve(self, connection: Connection, serve: Callable[[Connection], None]) -> None:
        try:
            serve(connection)
        except Gone:
            pass
        except (HttpError, SessionError) as error:
            self._answer_error(connection, error.status, str(error))
        except Refused as error:
            self._answer_error(connection, 403, str(error))
        except Exception:
            logger.exception("A broker request failed")
            self._answer_error(connection, 500, "OMA couldn't answer this request.")
        finally:
            with self._lock:
                self._waiting.pop(connection, None)
            connection.close()

    @staticmethod
    def _answer_error(connection: Connection, status: int, message: str) -> None:
        if connection.answered:
            return  # Part of an answer is out. Without its end mark the caller sees that it was cut.
        try:
            connection.send_json(status, {"error": message})
        except Gone:
            pass

    # ------------------------------------------------------------------------ the gate

    def _gate_connection(self, connection: Connection) -> None:
        with self._lock:
            self._waiting[connection] = None
            oldest = self._waiting.popitem(last=False)[0] if len(self._waiting) > WAITING else None
        if oldest is not None:
            try:
                oldest.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        head = connection.read_head()
        token = head.bearer()
        caller = self.store.caller(token)
        if caller is None:
            self._note_refused()
            raise HttpError(401, "This pass isn't valid. It ends with its command or session.")
        with self._lock:
            self._waiting.pop(connection, None)
        with self._request(caller) as running:
            # Its pass may have ended between the check and this line.
            if self.store.caller(token) is None:
                raise HttpError(401, "This pass has ended.")
            self._route(connection, head, running)

    def _note_refused(self) -> None:
        # One line at a time, or a flood of bad passes would push everything else out of the log.
        with self._lock:
            self._refused += 1
            count, now = self._refused, time.monotonic()
            if now - self._refused_at < 10:
                return
            self._refused, self._refused_at = 0, now
        audit.event("pass refused", count=count)

    @contextmanager
    def _request(self, caller: Caller) -> Iterator[_Running]:
        session_id, running = caller.session.id, _Running(caller)
        with self._lock:
            if self._stopping.is_set():
                raise HttpError(503, "OMA is stopping. Try again in a minute.")
            if self._requests[session_id] >= SESSION_REQUESTS:
                raise HttpError(429, "Too many commands run at once in this session. Wait for one to end.")
            self._requests[session_id] += 1
            self._running.add(running)
        try:
            yield running
        finally:
            with self._lock:
                self._running.discard(running)
                self._requests[session_id] -= 1
                if not self._requests[session_id]:
                    del self._requests[session_id]

    @contextmanager
    def _memory(self, session_id: str, size: int) -> Iterator[None]:
        if size <= SMALL:
            yield
            return
        with self._lock:
            if self._held[session_id] + size > MAX_REQUEST or sum(self._held.values()) + size > MEMORY:
                raise HttpError(429, "Other commands are sending large files. Try again when they have finished.")
            self._held[session_id] += size
        try:
            yield
        finally:
            with self._lock:
                self._held[session_id] -= size
                if not self._held[session_id]:
                    del self._held[session_id]

    def _route(self, connection: Connection, head: Head, running: _Running) -> None:
        run, connector = head.path == RUN_PATH, head.path == CONNECTOR_PATH
        camofox = head.path.startswith(f"{CAMOFOX_PREFIX}/")
        if not (run or connector or camofox):
            raise HttpError(404, "There is nothing at this address.")
        if (run or connector) and (head.method != "POST" or head.query):
            raise HttpError(405, "Send this request with POST.")
        if running.caller.session.web == "none" and not connector:
            raise HttpError(403, "Collectors and watchers can only call their campaign's connected accounts.")
        limit = MAX_REQUEST if run else MAX_CONNECTOR if connector else MAX_CAMOFOX
        with self._memory(running.caller.session.id, min(head.length, limit)):
            body = connection.read_body(head, limit)
            if run:
                request = parse_run(body)
                del body
                self._run(connection, running, request)
            elif connector:
                self._connector(connection, running.caller, body)
            else:
                self._camofox(connection, running, head, body)

    def _run(self, connection: Connection, running: _Running, request: Request) -> None:
        from hermes_cli.oma_broker import table

        connection.start(200, {"Content-Type": "application/x-ndjson"})
        events = iter(table.run(running.caller, request))
        watch = _Watch(connection, running, RUN_SECONDS)
        try:
            for line in self._lines(events, running, watch):
                connection.piece(line)
            connection.end()
        finally:
            watch.end()
            close = getattr(events, "close", None)
            if close is not None:
                close()

    def _lines(self, events: Iterator[Event], running: _Running, watch: _Watch) -> Iterator[bytes]:
        """Every line of the answer. The last one is always ``exit``, ``need`` or ``exec``."""
        printed = saved = 0
        try:
            for event in events:
                if running.stop.is_set():
                    if watch.left:
                        raise Gone
                    yield from _ending("\nOMA stopped this command: it took too long.\n" if watch.late else _ENDED,
                                       124 if watch.late else 130)
                    return
                printed += len(event.data) if isinstance(event, Output) else 0
                saved += len(event.data) if isinstance(event, WriteFile) else 0
                if printed > MAX_OUTPUT or saved > MAX_REQUEST:
                    yield from _ending("\nOMA stopped this command: its output is too large.\n", 1)
                    return
                yield from event_lines(event)
                if isinstance(event, (Exit, Need, Exec)):
                    return
        except Refused as refused:
            yield from _ending(f"{refused}\n", refused.code)
            return
        except (Gone, HttpError):
            raise
        except Exception:
            logger.exception("A command failed")
        yield from _ending("OMA couldn't finish this command. Try again.\n", 70)

    def _connector(self, connection: Connection, caller: Caller, body: bytes) -> None:
        from hermes_cli.oma_broker import connectors

        began = time.monotonic()
        answer = connectors.call(caller, body)
        audit.log(caller, "connector", "ok" if answer.get("ok") else str(answer.get("kind", "failed")),
                  seconds=time.monotonic() - began)
        connection.send_json(200, answer)

    def _camofox(self, connection: Connection, running: _Running, head: Head, body: bytes) -> None:
        from hermes_cli.oma_broker import camofox

        path = head.path.removeprefix(CAMOFOX_PREFIX)
        # A path Camofox could read as another one than the broker checked.
        if any(part in (".", "..") or "/" in part or "\\" in part or not part.isprintable()
               for part in map(unquote, path.split("/"))) or "//" in path:
            raise HttpError(400, "The address isn't valid.")
        headers = {name: value for name, value in head.headers.items() if name not in ("authorization", "cookie", "host")}
        began = time.monotonic()
        status, answer, pieces = camofox.handle(
            running.caller, head.method, f"{path}?{head.query}" if head.query else path, headers, body)
        try:
            # The path can hold what the agent typed, so only its first words are recorded.
            audit.log(running.caller, f"camofox {head.method} {'/'.join(path.split('/')[:2])}", str(int(status)),
                      seconds=time.monotonic() - began)
            connection.start(status, answer)
            for piece in pieces:
                if running.stop.is_set():
                    raise Gone
                connection.piece(piece)
            connection.end()
        finally:
            close = getattr(pieces, "close", None)
            if close is not None:
                close()

    # ------------------------------------------------------------------------ the control socket

    def _control_connection(self, connection: Connection) -> None:
        from hermes_cli.gateway_runtime_discovery import socket_peer_uid

        uid = socket_peer_uid(connection.sock)  # None on Windows, where the key below decides
        if uid is not None and uid not in (0, os.getuid()):  # root is the supervisor of an installed OMA
            raise HttpError(403, "Only OMA itself may use this socket.")
        with self._lock:
            if self._control >= CONTROL_CONNECTIONS:
                raise HttpError(503, "The broker is busy. Try again.")
            self._control += 1
        try:
            head = connection.read_head()
            if not local_socket.allowed(head.headers, self._control_key):
                raise HttpError(403, "Only OMA itself may use this socket.")
            body = connection.read_body(head, MAX_CONTROL)
            status, answer = self._control_answer(head, body, _peer_pid(connection.sock))
        finally:
            with self._lock:
                self._control -= 1
        connection.send_json(status, answer)

    def _control_answer(self, head: Head, body: bytes, pid: int | None) -> tuple[int, dict]:
        route = head.method, head.path
        if head.query:
            raise HttpError(404, "There is nothing at this address.")
        if route == ("GET", "/health"):
            ready = self._proxy is None or self._proxy.alive
            return (200, {"status": "ok"}) if ready else (503, {"status": "the web proxy stopped"})
        if route == ("GET", "/v1/sessions"):
            return 200, {"sessions": self.store.ids()}
        if route == ("POST", "/v1/sessions"):
            return 200, self._open_session(json_object(body), pid)
        if route == ("POST", "/v1/passes"):
            value = fields(json_object(body), {"session", "turn"}, {"task_id", "subagent", "actor"})
            token, pass_id = self.store.add_pass(value["session"], value["turn"], task_id=value.get("task_id"),
                                                 subagent=value.get("subagent", False), actor=value.get("actor"))
            return 200, {"pass": token, "id": pass_id}
        if head.method == "DELETE":
            for prefix, end in (("/v1/sessions/", self.close_session), ("/v1/passes/", self.store.end_pass)):
                if head.path.startswith(prefix):
                    return 200, {"ended": end(head.path.removeprefix(prefix))}
        return self._approvals(head, body)

    def _open_session(self, value: Mapping, pid: int | None) -> dict:
        value = fields(dict(value), {"profile", "chat_session_id"}, {"kind", "task_id"})
        opened = self.store.open(value["profile"], value["chat_session_id"], value.get("kind", "agent"), pid=pid,
                                 task_id=value.get("task_id"))
        session = opened.session
        audit.event("session opened", session=session.id, agent=session.profile, campaign=session.campaign_id,
                    kind=value.get("kind", "agent"), chat=session.chat_session_id)
        return {"session": session.id, "web_token": opened.web_token, "role": session.role,
                "campaign_id": session.campaign_id,
                "mounts": [{"path": str(mount.path), "write": mount.write} for mount in opened.mounts]}

    @staticmethod
    def _approvals(head: Head, body: bytes) -> tuple[int, dict]:
        listing = (head.method, head.path) == ("GET", "/v1/approvals")
        one = _APPROVAL.fullmatch(head.path) if head.method == "POST" else None
        if not listing and one is None:
            raise HttpError(404, "There is nothing at this address.")
        from hermes_cli.oma_broker import approvals

        if listing:
            return 200, {"approvals": approvals.pending()}
        approve = fields(json_object(body), {"approve"})["approve"]
        if not isinstance(approve, bool):
            raise HttpError(400, "Say approve: true or false.")
        try:
            return 200, approvals.decide(one[1], approve)
        except LookupError:
            raise HttpError(404, "This approval doesn't exist any more.") from None
        except Refused as refused:
            raise HttpError(409, str(refused)) from None


class _Watch:
    """Stops a running command when its caller closes the connection or its time is up."""

    def __init__(self, connection: Connection, running: _Running, seconds: float) -> None:
        self.left = self.late = False
        self._done = Flag()
        self._thread = Thread(target=self._look, args=(connection, running, time.monotonic() + seconds),
                              name="oma-broker-watch", daemon=True)
        self._thread.start()

    def _look(self, connection: Connection, running: _Running, ends: float) -> None:
        while not self._done.wait(0.25):
            self.left = connection.left()
            self.late = not self.left and time.monotonic() >= ends
            if self.left or self.late:
                running.stop.set()
                return

    def end(self) -> None:
        self._done.set()
        self._thread.join()


def _ending(message: str, code: int) -> Iterator[bytes]:
    yield from event_lines(Output("stderr", message.encode("utf-8", "replace")))
    yield from event_lines(Exit(code))


# ---------------------------------------------------------------------------- the process

def _port(environment: Mapping[str, str], name: str) -> int | None:
    value = environment.get(name, "").strip()
    if not value:
        return None
    if not re.fullmatch(r"[1-9][0-9]{3,4}", value) or not 1024 <= int(value) <= 65535:
        raise BrokerError(f"{name} must be a port from 1024 to 65535.")
    return int(value)


def serve(environment: Mapping[str, str] = os.environ) -> None:
    """Run the broker until SIGTERM or SIGINT."""
    directory = environment.get(ENV_RUN_DIR, "")
    if not os.path.isabs(directory):
        raise BrokerError(f"{ENV_RUN_DIR} must name the broker's private folder.")
    os.umask(0o077)
    if not local_socket.WINDOWS:  # it has no such limit
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        wanted = 8192 if hard == resource.RLIM_INFINITY else min(8192, hard)
        if soft != resource.RLIM_INFINITY and soft < wanted:
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
    done = Flag()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: done.set())
    camofox = Path(directory).parent / CAMOFOX_FOLDER
    broker = Broker(Path(directory), gate_port=_port(environment, ENV_GATE_PORT), proxy_port=_port(environment, ENV_PROXY_PORT),
                    camofox=camofox if camofox.is_dir() else None)
    broker.start()
    logger.info("The broker is ready in %s", directory)
    try:
        sweep_at = time.monotonic() + SWEEP_SECONDS
        while not done.wait(max(0.0, min(LOOK_SECONDS, sweep_at - time.monotonic()))):
            if time.monotonic() >= sweep_at:
                broker.sweep()
                sweep_at = time.monotonic() + SWEEP_SECONDS
    finally:
        broker.stop()
