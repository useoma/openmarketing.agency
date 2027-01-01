"""Files of a sandbox without a shell command, for the backends that have a better way (OMA Desktop on Windows)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class Look(Protocol):
    @property
    def kind(self) -> str: ...  # file, folder, missing or other
    @property
    def size(self) -> int: ...
    @property
    def changed(self) -> float: ...


class Page(Protocol):
    """Some lines of a text, as ``sed -n`` and ``cut -b`` show them, and what there is to say about the whole file."""

    @property
    def kind(self) -> str: ...
    @property
    def size(self) -> int: ...
    @property
    def begin(self) -> bytes: ...  # of the file; when it has a zero byte there are no lines
    @property
    def lines(self) -> bytes: ...
    @property
    def newlines(self) -> int: ...
    @property
    def ended(self) -> bool: ...  # the last byte is a newline


class SandboxFiles(Protocol):
    """What the sandbox's own programs can see and change. Each raises the ``OSError`` that the same work raises here."""

    def look(self, path: str) -> Look: ...
    def changed(self, paths: Sequence[str]) -> list[float | None]: ...
    def read(self, path: str, at: int = 0, most: int | None = None) -> bytes: ...
    def page(self, path: str, first: int, last: int, cut: int) -> Page: ...
    def sha256(self, path: str) -> str: ...
    def names(self, path: str, most: int = 10_000) -> list[str]: ...
    def folders(self, path: str, pattern: str, most: int) -> tuple[list[str], bool]: ...
    def write(self, path: str, data: bytes) -> None: ...  # all of it or nothing, with the folders above it
    def folder(self, path: str) -> None: ...  # as ``mkdir -p``
    def move(self, path: str, to: str) -> None: ...
    def delete(self, path: str, *, tree: bool = False) -> None: ...  # *tree* as ``rm -rf``
    def real(self, path: str) -> str: ...


def files_of(env: Any) -> SandboxFiles | None:
    """None for an environment that only has its shell."""
    return env.files if isinstance(getattr(type(env), "files", None), property) else None
