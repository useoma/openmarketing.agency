"""Run the release's own ``hermes`` for a caller: in its profile's home, with a clean environment, on copies of its files."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from threading import Thread
import time

from hermes_cli._subprocess_compat import windows_hide_flags
from hermes_cli.oma_files import files as system_files

from .caller_env import environment
from .protocol import (ENV_RUN_DIR, MAX_OUTPUT, MAX_REQUEST, Caller, Event, Exit, FilePart, Output, Refused, Request,
                       WriteFile)
from .table import FileArg, OutputArg, find, own_profile

DEFAULT_TIMEOUT = 1800.0
QUIET = 1.0  # seconds without output before an empty Output lets the server notice a caller that left
_STOP_GRACE = 3.0
_RUNS = "oma-run-"
_LAUNCHER = "hermes.exe" if os.name == "nt" else "hermes"


def run_command(caller: Caller, request: Request) -> Iterator[Event]:
    """The handler of most rules: run the command as the caller typed it."""
    _, parsed = find(request, caller)
    yield from run_hermes(caller, request, parsed.argv)


def run_hermes(caller: Caller, request: Request, argv: Sequence[str], *, files: Mapping[str, FilePart] | None = None,
               env: Mapping[str, str] | None = None, timeout: float | None = None) -> Iterator[Event]:
    """Run the real ``hermes`` with *argv* and stream what it prints.

    ``FileArg`` arguments become private copies of the caller's files (*files*, or the request's own), ``OutputArg``
    arguments an empty place whose contents go back as ``WriteFile``. *env* adds names a handler has the right to give.
    While the command is quiet an empty ``Output`` comes every second. Closing this generator stops the command.
    """
    from hermes_cli.local_runtime.processes import spawn_server

    contents = request.files if files is None else files
    folder = Path(tempfile.mkdtemp(prefix=_RUNS, dir=_runs_folder())).resolve()
    try:
        work = folder / "work"
        work.mkdir()
        real, names, outputs = _swap(argv, contents, folder)
        names.append((str(work), request.cwd))
        names = _Names(names)
        with tempfile.TemporaryFile(dir=folder) as stdin:
            stdin.write(request.stdin)
            stdin.seek(0)
            # On Windows it runs in a job, which is what a process group is elsewhere.
            process, job = spawn_server(_command(caller, real), cwd=work, stdin=stdin, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, env=environment(caller, env), start_new_session=True,
                                        creationflags=windows_hide_flags())
        code = yield from _stream(process, names, timeout or DEFAULT_TIMEOUT, job)
        for path, place in outputs:
            yield from _written(path, place)
        yield Exit(code)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def remove_leftovers() -> None:
    """Delete the copies a broker that was killed left behind. Only for the start, before any command runs."""
    base = _runs_folder()
    for folder in Path(base or tempfile.gettempdir()).glob(f"{_RUNS}*"):
        if base is not None and not folder.is_symlink():
            shutil.rmtree(folder, ignore_errors=True)


def _runs_folder() -> str | None:
    base = os.environ.get(ENV_RUN_DIR)
    if not base:
        return None
    folder = Path(base) / "runs"
    folder.mkdir(mode=0o700, exist_ok=True)
    return str(folder)


def _command(caller: Caller, argv: Sequence[str]) -> list[str]:
    argv = [str(token) for token in argv]
    if argv[:1] == ["--run-module"]:
        return _hermes(argv[2:], argv[1])
    # Named first and always: a saved "active profile" or a later ``-p`` can't turn the command into someone else's.
    return _hermes(argv if argv[:1] == ["-p"] else ["-p", own_profile(caller), *argv])


def _hermes(argv: Sequence[str], module: str = "hermes_cli.main") -> list[str]:
    """This release's own launcher, never a ``hermes`` found on PATH."""
    from hermes_cli._launchers import installation_command
    from hermes_cli._startup_fast import project_root_str
    from pm.environments import committed_venv, payload_command_dir

    root = Path(project_root_str())
    folder = payload_command_dir(root)  # an installed release, and the one `make dev` builds
    if folder is not None and (launcher := folder / _LAUNCHER).is_file():
        return [str(launcher), *([] if module == "hermes_cli.main" else ["--run-module", module]), *argv]
    if committed_venv(root) is not None:
        return installation_command(root, argv, module=module)
    # A checkout's launcher takes its packages from the home it is used with, and this home has none, as in tests. The
    # broker runs, so its own packages are the right ones.
    paths = [str(root), *(os.path.abspath(path) for path in sys.path if path)]
    code = (f"import runpy, sys; sys.path[:0] = {paths!r}; sys.argv[0] = 'hermes'; "
            f"runpy.run_module({module!r}, run_name='__main__', alter_sys=True)")
    return [sys.executable, "-I", "-c", code, *argv]


# ---------------------------------------------------------------------------- the caller's files

def _swap(argv: Sequence[str], contents: Mapping[str, FilePart], folder: Path):
    real: list[str] = []
    names: list[tuple[str, str]] = []
    outputs: list[tuple[str, Path]] = []
    for i, token in enumerate(argv):
        if not isinstance(token, FileArg):
            real.append(str(token))
            continue
        slot = folder / str(i)
        slot.mkdir()
        place = slot / _safe_name(token.path)
        if isinstance(token, OutputArg):
            outputs.append((token.path, place))
        else:
            _save(place, contents.get(token.path, FilePart(missing=True)))
        names.append((str(place), token.path))
        real.append(f"{token.prefix}{place}")
    return real, names, outputs


def _safe_name(path: str) -> str:
    """The file's own name, which some commands show or check the ending of. Nothing else of the path is used."""
    name = os.path.basename(path.rstrip("/\\" if os.name == "nt" else "/"))
    if name in ("", ".", ".."):
        return "files"
    if "\0" in name or len(name.encode("utf-8", "surrogateescape")) > 200 or _more_than_a_name(name):
        raise Refused("A file name is too long or has a character that can't be used.")
    return name


def _more_than_a_name(name: str) -> bool:
    """Windows reads some names as another place: a path, a part of a file, or a device such as CON."""
    return os.name == "nt" and ("\\" in name or ":" in name or os.path.isreserved(name))


def _save(place: Path, part: FilePart) -> None:
    if part.missing:
        return  # the real command says itself that the file isn't there
    if part.entries is None:
        _write(place, part.data or b"")
        return
    place.mkdir()
    for name, data in part.entries.items():
        pieces = name.split("/")
        if "\0" in name or any(piece in ("", ".", "..") or _more_than_a_name(piece) for piece in pieces):
            raise Refused(f"The folder has a file name that can't be used: {name!r}")
        target = place.joinpath(*pieces)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _write(target, data)
        except OSError:
            raise Refused(f"The folder has a file name that can't be used: {name!r}") from None


def _write(target: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | system_files.O_NOFOLLOW
    with open(system_files.open(target, flags, 0o600), "wb") as file:
        file.write(data)


def _written(path: str, place: Path) -> Iterator[Event]:
    """What the command wrote at an output path: one file, or a folder of files. Links are never followed."""
    try:
        kind = place.lstat().st_mode
    except FileNotFoundError:
        return
    found = [(path, place)] if stat.S_ISREG(kind) else []
    if stat.S_ISDIR(kind):
        for parent, _, names in os.walk(place):
            found += ((f"{path.rstrip('/')}/{(Path(parent) / name).relative_to(place).as_posix()}", Path(parent) / name)
                      for name in sorted(names))
    left = MAX_REQUEST
    for name, file in found:
        info = file.lstat()
        if not stat.S_ISREG(info.st_mode):
            continue
        left -= info.st_size
        if left < 0:
            raise Refused("The result is too large to send back.", 1)
        yield WriteFile(name, file.read_bytes(), 0o755 if info.st_mode & 0o100 else 0o644)


class _Names:
    """Puts the caller's own file names back into output, also when a name is cut between two pieces of output."""

    def __init__(self, names: Iterable[tuple[str, str]]) -> None:
        self.names: dict[bytes, bytes] = {}
        for ours, theirs in names:
            # JSON output writes letters such as é as \\u00e9. Where both ways are the same, the plain name counts.
            for write in (str, lambda text: json.dumps(text)[1:-1]):
                self.names.setdefault(write(ours).encode("utf-8", "surrogateescape"),
                                      write(theirs).encode("utf-8", "surrogateescape"))
        longest_first = sorted(self.names, key=len, reverse=True)
        self.pattern = re.compile(b"|".join(map(re.escape, longest_first)))

    def put_back(self, data: bytes, *, last: bool) -> tuple[bytes, bytes]:
        """The finished output, and the end that may be the start of a name."""
        keep = 0 if last else max(self._open_end(data, name) for name in self.names)
        ready, rest = data[:len(data) - keep], data[len(data) - keep:]
        return self.pattern.sub(lambda found: self.names[found[0]], ready), rest

    @staticmethod
    def _open_end(data: bytes, name: bytes) -> int:
        start = data.find(name[:1], max(0, len(data) - len(name) + 1))
        while start != -1:
            if name.startswith(data[start:]):
                return len(data) - start
            start = data.find(name[:1], start + 1)
        return 0


# ---------------------------------------------------------------------------- the process

class _Pipes:
    """What the command prints, as it comes."""

    def __init__(self, process: subprocess.Popen) -> None:
        self._selector = selectors.DefaultSelector()
        for name, pipe in (("stdout", process.stdout), ("stderr", process.stderr)):
            os.set_blocking(pipe.fileno(), False)
            self._selector.register(pipe, selectors.EVENT_READ, name)

    @property
    def open(self) -> bool:
        return bool(self._selector.get_map())

    def read(self, seconds: float) -> list[tuple[str, bytes]]:
        """New output, or nothing after *seconds*. Empty bytes are the end of that pipe."""
        found = []
        for key, _ in self._selector.select(seconds):
            data = os.read(key.fd, 65536)
            if not data:
                self._selector.unregister(key.fileobj)
            found.append((key.data, data))
        return found

    def close(self) -> None:
        self._selector.close()


class _WindowsPipes:
    """The same on Windows, which can only wait for sockets: a thread reads each pipe."""

    def __init__(self, process: subprocess.Popen) -> None:
        self._found: Queue[tuple[str, bytes]] = Queue(8)
        self._open = {"stdout", "stderr"}
        self._threads = [Thread(target=self._copy, args=(name, pipe.fileno()), daemon=True)
                         for name, pipe in (("stdout", process.stdout), ("stderr", process.stderr))]
        for thread in self._threads:
            thread.start()

    def _copy(self, name: str, fd: int) -> None:
        data = b"-"
        while data:
            try:
                data = os.read(fd, 65536)
            except OSError:
                data = b""
            self._found.put((name, data))

    @property
    def open(self) -> bool:
        return bool(self._open)

    def read(self, seconds: float) -> list[tuple[str, bytes]]:
        try:
            name, data = self._found.get(timeout=seconds)
        except Empty:
            return []
        if not data:
            self._open.discard(name)
        return [(name, data)]

    def close(self) -> None:
        """After the command and all it started have ended, so nothing holds the pipes any more."""
        ends = time.monotonic() + _STOP_GRACE
        while any(thread.is_alive() for thread in self._threads) and time.monotonic() < ends:
            self.read(0.02)


def _stream(process: subprocess.Popen, names: _Names, timeout: float, job=None):
    ends = time.monotonic() + timeout
    waiting = {"stdout": b"", "stderr": b""}
    sent, gone_at = 0, None
    pipes = _Pipes(process) if job is None else _WindowsPipes(process)
    try:
        while pipes.open:
            ready = pipes.read(min(QUIET, max(0.0, ends - time.monotonic())))
            for name, data in ready:
                out, waiting[name] = names.put_back(waiting[name] + data, last=not data)
                sent += len(out)
                if sent > MAX_OUTPUT:
                    yield Output("stderr", b"\nOMA stopped this command: it printed too much.\n")
                    return 1
                if out:
                    yield Output(name, out)
            if ready:
                continue
            if time.monotonic() >= ends:
                yield Output("stderr", f"\nOMA stopped this command after {timeout:g} seconds.\n".encode())
                return 124
            # Something it started may still hold the pipes: the command itself is what counts.
            if process.poll() is not None:
                if gone_at is not None:
                    break
                gone_at = time.monotonic()
            yield Output("stdout", b"")
        for name, data in waiting.items():
            if data:
                yield Output(name, names.put_back(data, last=True)[0])
        while True:
            try:
                code = process.wait(min(QUIET, max(0.01, ends - time.monotonic())))
                return code if code >= 0 else 128 - code
            except subprocess.TimeoutExpired:
                if time.monotonic() >= ends:
                    yield Output("stderr", f"\nOMA stopped this command after {timeout:g} seconds.\n".encode())
                    return 124
                yield Output("stdout", b"")
    finally:
        if job is None:
            _stop(process)
        else:
            job.close()  # ends the command and everything that it started
        pipes.close()
        for pipe in (process.stdout, process.stderr):
            pipe.close()


def _stop(process: subprocess.Popen) -> None:
    """End the command and everything still in its process group."""
    for number, wait in ((signal.SIGTERM, _STOP_GRACE), (signal.SIGKILL, _STOP_GRACE)):
        if process.poll() is not None and number == signal.SIGTERM:
            continue
        try:
            os.killpg(process.pid, number)
        except (ProcessLookupError, PermissionError):
            break
        try:
            process.wait(wait)
        except subprocess.TimeoutExpired:
            pass
