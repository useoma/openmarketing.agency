"""OMA's end of ``session/files.py``: the files of a session, read and changed by a program in its container.

It raises the same ``OSError`` as if the files were opened here. Paths are the ones OMA has, and those of the session work too."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass

from plugins.oma_session_sandbox.desktop.windows.commands import Service
from plugins.oma_session_sandbox.desktop.windows.place import Place

_ANSWER_S = 60.0
_WALK_S = 15.0
_PART = 8 << 20  # of a file at once
_MAX = 1 << 30


@dataclass(frozen=True, slots=True)
class Look:
    kind: str  # file, folder, missing or other
    size: int
    changed: float


@dataclass(frozen=True, slots=True)
class Page:
    kind: str
    size: int = 0
    begin: bytes = b""
    lines: bytes = b""
    newlines: int = 0
    ended: bool = False


class Files:
    def __init__(self, place: Place, start: Callable[[], Service]) -> None:
        self._place, self._start = place, start
        self._lock = threading.Lock()
        self._service: Service | None = None
        self._closed = False

    # --- what the file tools need
    def look(self, path: str) -> Look:
        said, _ = self._ask("look", path=self._there(path))
        return Look(said["kind"], said["bytes"], said["changed"])

    def changed(self, paths: Sequence[str]) -> list[float | None]:
        return self._ask("many", paths=[self._there(path) for path in paths])[0]["changed"]

    def read(self, path: str, at: int = 0, most: int | None = None) -> bytes:
        """Up to *most* bytes from *at* on."""
        parts, there, left = [], self._there(path), _MAX if most is None else most
        while left > 0:
            _, part = self._ask("read", path=there, at=at, most=min(left, _PART))
            parts.append(part)
            at, left = at + len(part), left - len(part)
            if len(part) < _PART:
                break
        return b"".join(parts)

    def page(self, path: str, first: int, last: int, cut: int) -> Page:
        """Lines *first* to *last* of a text, each cut after *cut* bytes, and what there is to say about the whole file."""
        said, data = self._ask("page", path=self._there(path), first=first, last=last, cut=cut)
        if said["kind"] != "file":
            return Page(said["kind"])
        begin = said["begin"]
        return Page("file", said["bytes"], data[:begin], data[begin:], said["newlines"], said["ended"])

    def sha256(self, path: str) -> str:
        return self._ask("digest", path=self._there(path))[0]["sha256"]

    def names(self, path: str, most: int = 10_000) -> list[str]:
        return self._ask("names", path=self._there(path), most=most)[0]["names"]

    def folders(self, path: str, pattern: str, most: int) -> tuple[list[str], bool]:
        """The folders in *path* with a name like *pattern*, and whether that is all of them."""
        said, _ = self._ask("folders", path=self._there(path), pattern=pattern, most=most, seconds=_WALK_S)
        return [self._place.outside(folder) for folder in said["folders"]], said["all"]

    def write(self, path: str, data: bytes) -> None:
        """All of it or nothing. Makes the folders above it."""
        self._ask("write", data, path=self._there(path))

    def move(self, path: str, to: str) -> None:
        self._ask("move", path=self._there(path), to=self._there(to))

    def folder(self, path: str) -> None:
        self._ask("folder", path=self._there(path))

    def delete(self, path: str, *, tree: bool = False) -> None:
        self._ask("delete", path=self._there(path), tree=tree)

    def real(self, path: str) -> str:
        """Where *path* leads, with OMA's own names."""
        return self._place.outside(self._ask("real", path=self._there(path))[0]["path"])

    # --- the program
    def _there(self, path: str) -> str:
        inside = self._place.inside(path)
        if inside.startswith("\\\\"):  # another computer, or a device
            raise OSError(22, "Not a path of this session", path)
        return inside

    def _ask(self, what: str, body: bytes = b"", **words: object) -> tuple[dict, bytes]:
        question = json.dumps({"do": what, "size": len(body), **words}).encode() + b"\n" + body
        with self._lock:
            if self._closed:
                raise OSError(5, "This session has ended")
            service = self._service = self._service or self._start()
            watch = threading.Timer(_ANSWER_S, service.job.end)  # health: allow HX012 -- it only ends a program that hangs
            watch.daemon = True
            watch.start()
            said = None
            try:
                service.sink.write(question)
                service.sink.flush()
                if line := service.source.readline():
                    said = json.loads(line)
                    data = service.source.read(said["size"])
                    said = said if len(data) == said["size"] else None
            except (OSError, ValueError, KeyError, TypeError):
                said = None
            finally:
                watch.cancel()
            if not isinstance(said, dict):
                self._end()  # the next question starts a new one
                raise OSError(5, "The session's files did not answer")
        if "errno" in said:
            raise OSError(said["errno"], said["error"], str(words.get("path", "")))
        return said, data

    def _end(self) -> None:
        service, self._service = self._service, None
        if service is not None:
            with suppress(OSError):
                service.end()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._end()
