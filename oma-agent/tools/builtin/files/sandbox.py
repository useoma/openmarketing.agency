"""The file tools for a sandbox without Bash (OMA Desktop on Windows).

Files are read and changed by the sandbox's own program for that (``terminal_backends.sandbox_files``). ripgrep, git and the
linters are started there without a shell. Everything else, such as what the model is told, is that of the other file tools.
"""

from __future__ import annotations

import base64
import codecs
import os
import re
import shlex
import subprocess
import threading
import time
from collections.abc import Sequence
from typing import Any

from agent.memory_provider import spawn_context_thread
from terminal_backends.config import plugin_sandbox_home
from terminal_backends.sandbox_files import SandboxFiles
from tools import context as tool_interrupt
from tools.builtin.files.binary import has_binary_extension
from tools.builtin.files.models import (
    ExecuteResult, ReadResult, SearchResult, WriteResult, _detect_line_ending, normalize_read_pagination)
from tools.builtin.files.operations import Shell, ShellFileOperations, _TooLarge
from tools.builtin.files.search import (
    _MATCH_WINDOW_ROWS, _PREVIEW_CHARS, Searcher, _drain_stderr_capped, _match_window, _omitted_diagnostics_line)

_FOLDERS = 1000
_TEXT_MOST = 50 << 20
_DENIED = re.compile(r": [^:\n]*\(os error 5\)$", re.MULTILINE)  # Windows says it in the person's language


def why(error: OSError) -> str:
    return error.strerror or str(error)


def _failed(error: OSError) -> ExecuteResult:
    return ExecuteResult(stdout=why(error), exit_code=1)


class SandboxShell(Shell):
    """``run`` starts one program. There is no shell, so nothing but words and quotes means anything."""

    def __init__(self, env: Any, cwd: str | None = None) -> None:
        super().__init__(env, cwd)
        self._programs: dict[str, str] = {}

    @property
    def files(self) -> SandboxFiles:
        return self.env.files

    def quote(self, arg: str, translate_path: bool = True) -> str:
        return shlex.quote(arg)

    def quote_native(self, arg: str) -> str:
        return shlex.quote(arg)

    def native_path(self, path: str) -> str:
        """``~`` is the home of the session."""
        return os.path.normpath(os.path.join(self.cwd, self.expand_path(path)))

    def expand_path(self, path: str) -> str:
        home = plugin_sandbox_home(self.env)
        return home + path[1:] if home and (path == "~" or path[:2] in {"~/", "~\\"}) else path

    def has_command(self, cmd: str, cwd: str | None = None) -> bool:
        return self.resolve_command(cmd) is not None

    def resolve_command(self, cmd: str) -> str | None:
        """Windows has a ``find`` that is another program."""
        if cmd in {"find", "grep"}:
            return None
        if found := self._programs.get(cmd) or self.env.which(cmd):
            self._programs[cmd] = found
        return found

    def cat(self, path: str) -> ExecuteResult:
        try:
            return ExecuteResult(stdout=self.files.read(self.native_path(path), most=_TEXT_MOST).decode("utf-8", "replace"))
        except OSError as error:
            return _failed(error)

    def names(self, folder: str, most: int) -> list[str]:
        try:
            return self.files.names(self.native_path(folder), most)
        except OSError:
            return []

    def run(self, command: str, cwd: str | None = None, timeout: int | None = None, stdin_data: str | None = None) -> ExecuteResult:
        name, *words = [word for word in shlex.split(command) if word != "2>&1"]
        argv = [name, *(self.env.inside(word) if os.path.isabs(word) else word for word in words)]
        return self.program(argv, cwd=cwd, data=(stdin_data or "").encode("utf-8", "surrogateescape"), timeout=timeout or 60)

    def program(self, argv: Sequence[str], *, cwd: str | None = None, data: bytes = b"", timeout: float = 60, lines: int | None = None,
                errors: bool = True) -> ExecuteResult:
        """What it printed: as errors first, then no more than *lines* of the rest. It is ended when there are as many, and then
        its result is 0. 127 says that there is no such program, 124 that it took too long and 130 that the person stopped it."""
        found = argv[0] if os.path.isabs(argv[0]) else self.resolve_command(argv[0])
        if found is None:
            return ExecuteResult(stdout=f"{argv[0]}: command not found", exit_code=127)
        try:
            stream = self.env.start_program([found, *argv[1:]], cwd or self.cwd, errors=errors)
        except (OSError, RuntimeError) as error:
            return ExecuteResult(stdout=str(error), exit_code=126)
        rows: list[bytes] = []
        wrong: list[bytes] = []
        left_out, enough = [0], threading.Event()

        def write() -> None:
            try:
                with stream.stdin as sink:
                    sink.write(data)
            except OSError:  # it doesn't want all of it
                pass

        def read() -> None:
            for row in stream.stdout:
                rows.append(row)
                if lines is not None and len(rows) >= lines:
                    enough.set()
                    return

        reader = spawn_context_thread(read, name="sandbox-program-output")
        others = [spawn_context_thread(write, name="sandbox-program-input")]
        if stream.stderr is not None:
            others.append(spawn_context_thread(_drain_stderr_capped, name="sandbox-program-errors", args=(stream.stderr, wrong, left_out)))
        for thread in (reader, *others):
            thread.start()
        code, until = None, time.monotonic() + timeout
        while reader.is_alive() and code is None:
            reader.join(0.05)
            code = 130 if tool_interrupt.is_interrupted() else 124 if time.monotonic() > until else None
        if code is not None or enough.is_set():
            stream.kill()
        for thread in (reader, *others):
            thread.join(5)
        try:
            ended = stream.wait(5)
        except subprocess.TimeoutExpired:  # it has closed its output and goes on
            stream.kill()
            ended = 124
        finally:
            if not any(thread.is_alive() for thread in (reader, *others)):  # else closing would wait for it
                stream.close()
        said = b"".join(wrong).decode("utf-8", "replace")
        if left_out[0]:
            said = f"{said.rstrip()}\n{_omitted_diagnostics_line(left_out[0])}\n"
        said = (said + b"".join(rows).decode("utf-8", "replace")).replace("\r\n", "\n")
        if code == 124:
            said += f"\n[Command timed out after {timeout:g}s]"
        elif code == 130:
            said += "\n[Command interrupted]"
        return ExecuteResult(stdout=said, exit_code=code if code is not None else 0 if enough.is_set() else ended)


class SandboxSearcher(Searcher):
    """With ripgrep, which OMA has. There is nothing else to search with."""

    shell: SandboxShell

    def _run_rg_bounded(self, words: list[str], fetch_limit: int, timeout: int, *, merge_stderr: bool = False, native_ok: bool = True,
                        shell_prefix: str = "", row_mark: str = "") -> ExecuteResult:
        argv = shlex.split(" ".join(words))
        roots = argv[len(argv) - argv[::-1].index("--"):] if "--" in argv else []
        names = [self.shell.env.inside(root) if os.path.isabs(root) else root for root in roots]
        result = self.shell.program([*argv[:len(argv) - len(roots)], *names], timeout=timeout, lines=fetch_limit, errors=merge_stderr)
        # It names each file as the folder was named to it. The model gets the name it used itself.
        begins = [(name, root) for name, root in zip(names, roots, strict=True) if name != root]

        def row(text: str) -> str:
            found = next(((name, root) for name, root in begins if text.startswith((name, f"rg: {name}"))), None)
            text = text.replace(*found, 1) if found else text
            return text if text.startswith("rg: ") or not text else row_mark + text

        said = _DENIED.sub(": Permission denied (os error 13)", result.stdout)
        return ExecuteResult(stdout="\n".join(map(row, said.split("\n"))), exit_code=result.exit_code)

    def _path_exists_probe(self, path: str) -> ExecuteResult:
        try:
            return ExecuteResult(stdout="not_found" if self.shell.files.look(self.shell.native_path(path)).kind == "missing" else "exists")
        except OSError as error:
            return ExecuteResult(exit_code=1, cwd_error=f"Cannot search '{path}': {why(error)}")

    def _names(self, folder: str, most: int, cwd: str | None) -> list[str]:
        return self.shell.names(folder, most)

    def _filter_gitignored_paths(self, paths: list[str], root: str) -> list[str]:
        inside = self.shell.env.inside
        git = ["git", "-c", "core.fsmonitor=false", "-C", inside(self.shell.native_path(root))]
        if not paths or self.shell.program([*git, "rev-parse", "--is-inside-work-tree"], timeout=10).exit_code:
            return paths
        names = {inside(self.shell.native_path(path)): path for path in paths}
        result = self.shell.program([*git, "check-ignore", "-z", "--stdin"], timeout=10, errors=False, data="\0".join(names).encode())
        ignored = {names.get(name) for name in result.stdout.split("\0")}
        return [path for path in paths if path not in ignored]

    def _sort_paths_by_mtime(self, paths: list[str]) -> list[str]:
        """A file that has gone comes last."""
        try:
            times = self.shell.files.changed([self.shell.native_path(path) for path in paths]) if len(paths) > 1 else []
        except OSError:
            times = []
        return [path for _, path in sorted(zip(times, paths, strict=True), key=lambda pair: pair[0] or 0.0, reverse=True)] if times else paths

    def _search_directories_with_find(self, pattern: str, path: str, fetch_limit: int) -> tuple[list[str], str | None]:
        root = self.shell.native_path(path)
        try:
            found, _all = self.shell.files.folders(root, pattern, _FOLDERS) if fetch_limit > 0 else ([], True)
        except OSError:
            return [], None
        named = [os.path.join(path, os.path.relpath(folder, root)) for folder in found]
        return self._sort_paths_by_mtime(self._filter_gitignored_paths(named, path))[:fetch_limit], None

    def _window_long_matches(self, result: SearchResult, pattern: str, rg_executable: str) -> None:
        """See ``Searcher``: for each long line, where on it the first match is, and then the text around that."""
        half = (_PREVIEW_CHARS - 6) // 2
        span = 4 * half
        for match in [match for match in result.matches if len(match.content) >= _PREVIEW_CHARS][:_MATCH_WINDOW_ROWS]:
            path = self.shell.native_path(match.path)
            found = self.shell.program([rg_executable, "-n", "-o", "-b", "-E", "none", "--max-columns", "64", "-e", pattern, "--",
                                        self.shell.env.inside(path)], timeout=10, errors=False)
            at = re.search(rf"^{match.line_number}:(\d+):", found.stdout, re.MULTILINE)
            if at is None:
                continue
            start = max(0, int(at[1]) - span)
            try:
                around = self.shell.files.read(path, start, 2 * span)
            except OSError:
                continue
            match.content = _match_window(f"{int(at[1]) - start}\n{base64.b64encode(around).decode()}", half, span) or match.content


class SandboxFileOperations(ShellFileOperations):
    shell: SandboxShell

    def __init__(self, env: Any, cwd: str | None = None) -> None:
        super().__init__(env, cwd, shell=SandboxShell(env, cwd), searcher=SandboxSearcher)

    @property
    def _files(self) -> SandboxFiles:
        return self.shell.files

    # --- reading
    def read_file(self, path: str, offset: int = 1, limit: int = 2000) -> ReadResult:
        from tools.results import get_max_line_length  # health: allow PLC0415 -- as the other file tools do

        path = self._expand_path(path)
        offset, limit = normalize_read_pagination(offset, limit)
        if self._is_image(path) or has_binary_extension(path):
            return self._read_file_sequential(path, offset, limit)  # it reads no more of such a file than its beginning
        last = offset + limit - 1
        try:
            page = self._files.page(self._native_path(path), offset, last, 4 * get_max_line_length() + 1)
        except OSError as error:
            return ReadResult(error=f"Failed to read file: {path}: {why(error)}")
        if page.kind != "file":
            return self._read_file_missing(path, offset, limit) if page.kind == "missing" else self._not_regular_error(path)
        if self._is_likely_binary_bytes(page.begin):
            return self._read_binary_file(path, offset, limit, page.size, page.begin)
        return self._assemble_read_result(page.lines.decode("utf-8", "replace"), offset=offset, end_line=last, total_lines=page.newlines,
                                          file_size=page.size, file_ends_with_newline=page.ended if page.size else None)

    def _probe_regular_file(self, path: str) -> tuple[int, str]:
        try:
            look = self._files.look(self._native_path(path))
        except OSError as error:
            return 0, f"Cannot read '{path}': {why(error)}"
        return look.size, {"file": "ok", "missing": "missing"}.get(look.kind, "not_regular")

    def _sample_file_bytes(self, path: str, length: int = 1000) -> bytes | None:
        try:
            return self._files.read(self._native_path(path), most=length)
        except OSError:
            return None

    def _read_exact_bytes(self, path: str, max_bytes: int | None = None) -> tuple[bytes | None, ExecuteResult | None]:
        try:
            data = self._files.read(self._native_path(path), most=None if max_bytes is None else max_bytes + 1)
        except OSError as error:
            return None, ExecuteResult(stdout=f"{path}: {why(error)}", exit_code=1)
        if max_bytes is not None and len(data) > max_bytes:
            return None, _TooLarge(stdout=f"{path}: file is too large (over {max_bytes:,} bytes); read a range with offset/limit", exit_code=1)
        return data, None

    def _exec_python_snippet(self, snippet: str, py: str | None = None) -> ExecuteResult:
        return self.shell.program([py or "python", "-c", snippet], timeout=30)

    def _names(self, dir_path: str, most: int) -> list[str]:
        return self.shell.names(dir_path, most)

    def _base64_of(self, path: str) -> ExecuteResult:
        data, failed = self._read_exact_bytes(path)
        return ExecuteResult(stdout=base64.b64encode(data).decode()) if data is not None else failed or ExecuteResult(exit_code=1)

    # --- changing
    def _probe_write_target(self, path: str, pre_content: str | None, want_pre: bool) -> tuple[bool, str | None, str | None]:
        whole = want_pre and pre_content is None
        try:
            there = self._files.read(self._native_path(path), most=None if whole else 4096)
        except OSError:  # a new file; if it can't be read, the writing says why
            there = b""
        text = there.decode("utf-8", "replace")
        pre_content = text or None if whole else pre_content
        sample = pre_content or text
        return there.startswith(codecs.BOM_UTF8), pre_content, _detect_line_ending(sample) if sample else None

    def _atomic_write(self, path: str, content: str) -> ExecuteResult:
        try:
            self._files.write(self._native_path(path), content.encode("utf-8", "surrogateescape"))
        except OSError as error:
            return _failed(error)
        return ExecuteResult()

    def _disk_sha(self, path: str) -> str | None:
        return self._files.sha256(self._native_path(path))

    def _rename(self, src: str, dst: str) -> ExecuteResult:
        try:
            self._files.move(self._native_path(src), self._native_path(dst))
        except OSError as error:
            return _failed(error)
        return ExecuteResult()

    def _unlink(self, path: str) -> WriteResult:
        full = self._native_path(path)
        try:
            kind = self._files.look(full).kind
            if kind == "folder":
                return WriteResult(error=f"Failed to delete {path}: is a directory: {path}")
            if kind != "missing":
                self._files.delete(full)
        except OSError as error:
            return WriteResult(error=f"Failed to delete {path}: {why(error)}")
        return WriteResult()
