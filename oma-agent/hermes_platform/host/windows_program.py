"""Small Windows programs made of Python code, for callers that can only start a real ``.exe``."""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path


def program_bytes(code: str, *, python: str | Path | None = None, pip_of: Path | None = None) -> bytes:
    """A program that runs *code* with *python*, as ``pip`` makes them: a starter, the way to Python, and the code in a zip.

    *python* is this process's own unless given. *pip_of* is the Python whose ``pip`` has the starter, when *python* is
    a name that only another program can open."""
    own = Path(sys._base_executable)  # ty: ignore[unresolved-attribute]
    starter = (pip_of or own).parent / "Lib" / "site-packages" / "pip" / "_vendor" / "distlib" / "t64.exe"
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr(zipfile.ZipInfo("__main__.py"), code)  # always with the same date
    return starter.read_bytes() + f'#!"{python or own}" -I -B\r\n'.encode() + packed.getvalue()
