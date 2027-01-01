"""The stand-in ``hermes`` and ``oma`` commands of a session container.

They run nothing themselves. A command goes to OMA's broker with its arguments, its input and the files the broker
asks for, and the broker's answer becomes this command's output, files and exit code. Standard library only.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterator
import http.client
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading

BROKER = ("oma-gate", 8080)
PASS_ENV = "OMA_PASS"
RUN_PATH = "/v1/run"
MAX_REQUEST = 256 * 1024 * 1024  # the broker's limit for one request
MAX_FILES = 10_000
NEED_ROUNDS = 2
HIDDEN = b"[password hidden]"

UNREACHABLE = 69  # the broker can't be reached, or went away before it finished
BAD_ANSWER = 70  # an answer this client doesn't understand
REFUSED = 77  # the pass isn't valid

_CHUNK = 1 << 16
_IDLE = 1.0  # seconds to wait for input that may never come
_FD_PATH = re.compile(r"/dev/(?:fd/(\d+)|stdin)|/proc/self/fd/(\d+)")


class ClientError(Exception):
    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


class OutputClosed(Exception):
    """Whoever read our output has stopped, as in ``hermes ... | head -1``."""


def main(program: str, argv: list[str]) -> int:
    try:
        return _run(program, argv)
    except ClientError as error:
        _say(program, str(error))
        return error.code
    except OutputClosed:
        return 128 + 13  # as SIGPIPE, which Windows doesn't have
    except KeyboardInterrupt:
        return 128 + signal.SIGINT


def _say(program: str, text: str) -> None:
    try:
        _write_all(2, f"{program}: {text}\n".encode(errors="replace"))
    except OutputClosed:
        pass


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        try:
            view = view[os.write(fd, view):]
        except BlockingIOError:
            select.select([], [fd], [])
        except OSError as error:
            raise OutputClosed from error


def _run(program: str, argv: list[str]) -> int:
    token = os.environ.get(PASS_ENV, "")
    if not token:
        raise ClientError(f"this command has no pass ({PASS_ENV} is empty), so OMA can't tell who is asking. "
                          "Run it as a normal command of the session.", REFUSED)
    try:
        cwd = os.getcwd()
    except OSError:
        raise ClientError("the current folder no longer exists. Change to another one and try again.") from None
    given = Input(program)
    request = {"program": program, "argv": argv, "cwd": cwd, "files": {}}
    for _ in range(NEED_ROUNDS + 1):
        answer = _play(program, _send(token, request), cwd)
        if isinstance(answer, int):
            return answer
        if "exec" in answer:
            return _execute(answer["exec"], given)
        request["files"] |= _read_files(program, answer["need"], cwd, given)
    raise ClientError("OMA kept asking for more files, so the command was stopped. It did not run.", BAD_ANSWER)


# ---------------------------------------------------------------------------------------------------- the broker


def _send(token: str, request: dict) -> http.client.HTTPResponse:
    body = json.dumps(request).encode()
    if len(body) > MAX_REQUEST:
        raise ClientError(f"the input and files are too large to send (over {MAX_REQUEST >> 20} MB).")
    connection = http.client.HTTPConnection(*BROKER, timeout=10)
    try:
        connection.connect()
        # A command may take as long as it likes, but a broker that has vanished must not leave it hanging.
        connection.sock.settimeout(None)
        connection.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if hasattr(socket, "TCP_KEEPIDLE"):
            connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
        try:
            connection.request("POST", RUN_PATH, body, {
                "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Connection": "close"})
        except (BrokenPipeError, ConnectionResetError):
            pass  # refused before it read everything: the answer says why
        response = connection.getresponse()
    except (OSError, http.client.HTTPException) as error:
        raise ClientError(f"OMA can't be reached from this session ({str(error) or type(error).__name__}), so the "
                          "command did not finish. Wait a moment and try again.", UNREACHABLE) from None
    if response.status == 200:
        return response
    said = _reason(response)
    if response.status == 401:
        raise ClientError("OMA refused this command's pass. A pass ends with its command or session: start the command "
                          f"again as a new one.{said}", REFUSED)
    if response.status in {502, 503, 504}:
        raise ClientError(f"OMA's command service is not running right now. Wait a moment and try again.{said}", UNREACHABLE)
    if response.status == 413:
        raise ClientError(f"the input and files are too large to send.{said}")
    raise ClientError(f"OMA answered with an error (HTTP {response.status}).{said}", BAD_ANSWER)


def _reason(response: http.client.HTTPResponse) -> str:
    try:
        text = response.read(4096).decode(errors="replace").strip()
    except (OSError, http.client.HTTPException):
        return ""
    try:
        found = json.loads(text)
        text = str(found.get("error") or "") if isinstance(found, dict) else text
    except ValueError:
        pass
    return f" {text}" if text else ""


def _events(response: http.client.HTTPResponse) -> Iterator[dict]:
    while True:
        try:
            line = response.readline()
        except (OSError, http.client.HTTPException):
            line = b""
        if not line.endswith(b"\n"):
            raise ClientError("the connection to OMA ended before the command finished. It may have done its work: "
                              "check before you run it again.", UNREACHABLE)
        if line.strip():
            yield json.loads(line)


def _play(program: str, response: http.client.HTTPResponse, cwd: str) -> int | dict:
    """Show the answer as it arrives. Gives the exit code, or the ``need`` or ``exec`` that ends it."""
    unsaved = False
    with response:
        try:
            for event in _events(response):
                if "stdout" in event:
                    _write_all(1, _decode(event["stdout"]))
                elif "stderr" in event:
                    _write_all(2, _decode(event["stderr"]))
                elif "write" in event:
                    try:
                        _save(event["write"], cwd)
                    except (ClientError, OSError) as error:
                        unsaved = True
                        _say(program, f"can't save {event['write']['path']}: {getattr(error, 'strerror', None) or error}")
                elif "exit" in event:
                    return int(event["exit"]) or int(unsaved)
                elif "need" in event or "exec" in event:
                    return event
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    raise ClientError("OMA sent an answer this command doesn't understand. The session image may be older than OMA.",
                      BAD_ANSWER)


def _decode(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except binascii.Error as error:
        raise ValueError("bad base64") from error


# ------------------------------------------------------------------------------------------------------- the input


class Input:
    """What was piped into this command. Like any program it reads that only when the command needs it: the broker knows
    and asks for ``/dev/stdin``. Otherwise the first command in ``... | while read id; do hermes ... $id; done`` would
    swallow the whole list. It never waits for input that only looks open, such as the session's own."""

    def __init__(self, program: str) -> None:
        self._program = program
        self._data: bytes | None = None

    @property
    def used_up(self) -> bool:
        return self._data is not None

    def read(self) -> bytes:
        if self._data is None:
            self._data = self._all()
        return self._data

    def _all(self) -> bytes:
        if sys.stdin is None:  # closed: descriptor 0 may be another file by now
            return b""
        kind = os.fstat(0)
        if stat.S_ISREG(kind.st_mode):
            return self._until_the_end(None)
        if not (stat.S_ISFIFO(kind.st_mode) or stat.S_ISSOCK(kind.st_mode)):
            return b""
        if os.name == "nt":  # it can't wait for a pipe, and the session's own input is a file there
            waiting = threading.Timer(10, _say, (self._program, "waiting for input on stdin..."))
            waiting.daemon = True
            waiting.start()
            try:
                return self._until_the_end(None)
            finally:
                waiting.cancel()
        if stat.S_ISSOCK(kind.st_mode) or _session_input(kind):  # may stay silent
            return self._until_the_end(5 * _IDLE) if select.select([0], [], [], _IDLE)[0] else b""
        if not select.select([0], [], [], 10)[0]:
            _say(self._program, "waiting for input on stdin...")
        return self._until_the_end(None)

    def _until_the_end(self, patience: float | None) -> bytes:
        parts, size = [], 0
        while patience is None or select.select([0], [], [], patience)[0]:
            part = os.read(0, _CHUNK)
            if not part:
                break
            parts.append(part)
            size += len(part)
            if size > MAX_REQUEST:
                raise ClientError(f"the input is too large to send (over {MAX_REQUEST >> 20} MB).")
        return b"".join(parts)


def _session_input(kind: os.stat_result) -> bool:
    """Whether stdin is the one the whole ``docker exec`` got: that can stay open and silent for ever."""
    try:
        pid = os.getpid()
        while parent := int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[1]):
            pid = parent
        top = os.stat(f"/proc/{pid}/fd/0")
    except (OSError, ValueError, IndexError):
        return False
    return (top.st_dev, top.st_ino) == (kind.st_dev, kind.st_ino)


# ------------------------------------------------------------------------------------------------------- the files


def _area(path: str, cwd: str) -> str:
    """The folder a link at ``path`` may not lead out of: the mounted folder it is in, such as the work folder.

    Outside the mounted folders it is the current folder, or the file's own folder when it is somewhere else.
    """
    best = "/"
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as mounts:
            for line in mounts:
                point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[4])
                if len(point) > len(best) and _inside(path, point):
                    best = point
    except (OSError, IndexError):
        pass
    if best != "/":
        return best
    return cwd if _inside(path, cwd) else os.path.dirname(path)


def _inside(path: str, folder: str) -> bool:
    path, folder = os.path.normcase(path), os.path.normcase(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _resolve(path: str, cwd: str) -> str:
    """Where ``path`` really is. Refuses a link that leads out of its folder."""
    area = _area(os.path.normpath(os.path.join(cwd, path)), cwd)
    real = os.path.realpath(os.path.join(cwd, path))
    if not _inside(real, os.path.realpath(area)):
        raise ClientError(f"{path} is a link that leads out of {area}. Give the real file, or a copy of it.")
    return real


class _Budget:
    def __init__(self) -> None:
        self.bytes = MAX_REQUEST * 3 // 4  # as base64 it grows by a third
        self.files = MAX_FILES

    def take(self, path: str, size: int) -> None:
        self.bytes -= size
        self.files -= 1
        if self.bytes < 0:
            raise ClientError(f"{path} is too large to send (over {MAX_REQUEST * 3 // 4 >> 20} MB in total).")
        if self.files < 0:
            raise ClientError(f"{path} has too many files to send (over {MAX_FILES}).")


def _read_files(program: str, paths: list[str], cwd: str, given: Input) -> dict[str, dict]:
    budget = _Budget()
    return {path: _read_part(program, path, cwd, given, budget) for path in paths}


def _read_part(program: str, path: str, cwd: str, given: Input, budget: _Budget) -> dict:
    if (descriptor := _FD_PATH.fullmatch(path)) is not None:  # `--file /dev/stdin` or `--file <(jq ...)`
        number = int(descriptor[1] or descriptor[2] or 0)
        if number == 0:
            data = given.read()
            budget.take(path, len(data))
            return {"b64": base64.b64encode(data).decode()}
        try:
            with os.fdopen(os.dup(number), "rb") as file:
                data = file.read(budget.bytes + 1)
        except OSError:
            return {"missing": True}
        budget.take(path, len(data))
        return {"b64": base64.b64encode(data).decode()}
    real = _resolve(path, cwd)
    try:
        if not os.path.isdir(real):
            return {"b64": _read_file(real, path, budget)}
        entries, links = {}, []
        for folder, folders, names in os.walk(real, onerror=_raise):
            links += [name for name in folders if os.path.islink(os.path.join(folder, name))]
            for name in sorted(names):
                full = os.path.join(folder, name)
                if not stat.S_ISREG(os.lstat(full).st_mode):
                    links.append(name)
                    continue
                entries[os.path.relpath(full, real).replace(os.sep, "/")] = _read_file(full, path, budget)
    except (FileNotFoundError, NotADirectoryError):
        return {"missing": True}
    except OSError as error:
        raise ClientError(f"can't read {path}: {error.strerror}.", 1) from None
    if links:
        _say(program, f"links in {path} were left out: {', '.join(sorted(links)[:5])}{' ...' if len(links) > 5 else ''}")
    return {"entries": entries}


def _raise(error: OSError) -> None:
    raise error


def _read_file(real: str, path: str, budget: _Budget) -> str:
    flags = os.O_BINARY if os.name == "nt" else os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    descriptor = os.open(real, os.O_RDONLY | flags)
    with os.fdopen(descriptor, "rb") as file:
        kind = os.fstat(descriptor)
        if not stat.S_ISREG(kind.st_mode):
            raise ClientError(f"{path} is not a normal file.")
        budget.take(path, kind.st_size)
        return base64.b64encode(file.read(kind.st_size)).decode()


def _save(part: dict, cwd: str) -> None:
    path, data = part["path"], _decode(part["b64"])
    if path in {"/dev/stdout", "/dev/stderr", "/dev/null"}:
        if path != "/dev/null":
            _write_all(1 if path == "/dev/stdout" else 2, data)
        return
    real = _resolve(path, cwd)
    if os.path.exists(real) and not os.path.isfile(real):
        raise ClientError("it is not a normal file")
    folder = os.path.dirname(real)
    os.makedirs(folder, exist_ok=True)
    # Written beside the target and moved into place, so nobody sees half a file.
    descriptor, temporary = tempfile.mkstemp(prefix=".oma-", dir=folder)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            os.fchmod(descriptor, int(part.get("mode", 0o644)) & 0o777)
        os.replace(temporary, real)
    except BaseException:
        os.unlink(temporary)
        raise


# ----------------------------------------------------------------------------------------- a program of the session


class Mask:
    """Hides the given texts in a stream, also when one is split over two pieces."""

    def __init__(self, texts: list[str]) -> None:
        self._texts = sorted({text.encode() for text in texts if text}, key=len, reverse=True)
        self._found = re.compile(b"|".join(map(re.escape, self._texts))) if self._texts else None
        self._held = b""

    def feed(self, data: bytes, *, last: bool = False) -> bytes:
        if self._found is None:
            return data
        text = self._held + data
        keep = len(text) if last else self._open(text)
        out, done = [], 0
        for match in self._found.finditer(text):
            if match.start() >= keep:
                break
            out += [text[done:match.start()], HIDDEN]
            done = match.end()
        keep = max(keep, done)
        self._held = text[keep:]
        return b"".join([*out, text[done:keep]])

    def _open(self, text: bytes) -> int:
        """Where the end of ``text`` could still become one of the hidden texts."""
        for at in range(max(0, len(text) - len(self._texts[0]) + 1), len(text)):
            tail = text[at:]
            if any(len(tail) < len(hidden) and hidden.startswith(tail) for hidden in self._texts):
                return at
        return len(text)


def _execute(wanted: dict, given: Input) -> int:
    """Run a program here with what the broker gave for it, and hide the secrets in everything it prints."""
    try:
        argv = [str(word) for word in wanted["argv"]]
        env = {**os.environ, **{str(name): str(value) for name, value in (wanted.get("env") or {}).items()}}
        mask = Mask([str(text) for text in wanted.get("mask") or []])
        program = argv[0]
    except (KeyError, TypeError, AttributeError, IndexError):
        raise ClientError("OMA didn't say which program to run.", BAD_ANSWER) from None
    typed = None
    if given.used_up:
        typed = tempfile.TemporaryFile()
        typed.write(given.read())
        typed.seek(0)
    try:
        if os.name == "nt":  # it only finds the programs that end in .exe
            argv[0] = shutil.which(program) or program
        process = subprocess.Popen(argv, env=env, stdin=typed, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as error:
        missing = isinstance(error, FileNotFoundError)
        raise ClientError(f"can't run {program}: {error.strerror}.", 127 if missing else 126) from None
    finally:
        if typed is not None:
            typed.close()
    for number in (signal.SIGTERM, *([] if os.name == "nt" else [signal.SIGHUP])):
        signal.signal(number, lambda received, _frame: process.send_signal(received))
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C reaches the program itself, which decides
    assert process.stdout is not None
    output = process.stdout.fileno()
    try:
        while data := os.read(output, _CHUNK):
            _write_all(1, mask.feed(data))
        _write_all(1, mask.feed(b"", last=True))
    except OutputClosed:
        process.stdout.close()  # the program notices by itself, like in any pipe
        process.wait()
        raise
    code = process.wait()
    return code if code >= 0 else 128 - code
