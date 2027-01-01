"""Which folders the sessions of this install may use, and how they see them.

PowerShell and Node look at every folder above the one they work in, and a container is refused those of the person, such as
``C:\\Users``. So OMA's own folder is also a drive, ``O:`` where that is free, and the sessions work there. OMA itself goes on
with the real names: ``inside`` and ``outside`` change one into the other.
"""

from __future__ import annotations

import logging
import os
import re
from functools import cached_property
from pathlib import Path

from plugins.oma_session_sandbox.desktop.settings import why
from plugins.oma_session_sandbox.desktop.windows import appcontainer
from plugins.oma_session_sandbox.settings import SandboxError

logger = logging.getLogger(__name__)

_MOVED = 20_000  # files of one folder that are looked at for the rights they came with


class Place:
    def __init__(self, folder: Path, install: str) -> None:
        self.folder, self._install = folder.resolve(), install
        self._around = self._name("around", self.folder)

    @cached_property
    def drive(self) -> str:
        """Such as ``O:``. Made with the first session, and the app takes it away when OMA stops."""
        try:
            return appcontainer.letter(self.folder)
        except OSError as error:
            raise SandboxError(f"OMA got no drive letter for its folder, so this session can't start: {why(error)}.") from error

    @cached_property
    def _named(self) -> re.Pattern[str]:
        """The folder in any way it may be written: with either slash, doubled ones, and in any case."""
        return re.compile(r"[\\/]+".join(re.escape(part) for part in str(self.folder).split("\\")) + r"(?![\w.~-])", re.IGNORECASE)

    def inside(self, path: Path | str) -> str:
        """*path* as a session has to write it."""
        text = os.path.normpath(path)
        if os.path.normcase(text) == os.path.normcase(self.folder):
            return f"{self.drive}\\"
        return self._named.sub(lambda _: self.drive, text, count=1) if self._named.match(text) else text

    def outside(self, path: str) -> str:
        """*path* from a session as OMA has it."""
        text = os.path.normpath(path)
        return os.path.normpath(f"{self.folder}\\{text[2:]}") if text[:2].upper() == self.drive else text

    def words(self, text: str) -> str:
        """A command with the names that work in a session."""
        return self._named.sub(lambda _: self.drive, text)

    # --- rights
    def _name(self, what: str, path: Path) -> str:
        return appcontainer.capability(f"oma.{self._install}.{what}.{os.path.normcase(path)}")

    def give_programs(self, path: Path) -> tuple[str, ...]:
        """``give`` for a folder of many files that don't change. It notices when OMA was ended before it had reached them all."""
        done = self.folder / "session-rights" / self._name("read", path)
        names = self.give(path, again=not done.exists())
        done.parent.mkdir(exist_ok=True)
        done.touch()
        return names

    def give(self, path: Path, *, write: bool = False, again: bool = False) -> tuple[str, ...]:
        """The names a session needs in order to use *path* and all that is in it. Raises ``OSError``."""
        name = self._name("write" if write else "read", path)
        if not path.is_dir():
            # It may change the file but not take it away: in a container it can't either.
            appcontainer.allow(path, appcontainer.WRITE & ~appcontainer.DELETE if write else appcontainer.READ, name)
        elif write:
            appcontainer.allow(path, appcontainer.WRITE & ~appcontainer.DELETE, name, below=False)
            appcontainer.allow(path, appcontainer.WRITE, name, itself=False)
        else:
            appcontainer.allow(path, appcontainer.READ, name, again=again)
        return name, *self.way_to(path)

    def way_to(self, path: Path) -> tuple[str, ...]:
        """Let sessions see that the folders above *path* are there, as far up as they are OMA's."""
        for above in path.parents:
            if not above.is_relative_to(self.folder):
                break
            appcontainer.allow(above, appcontainer.PASS, self._around, below=False)
        return (self._around,)

    def mend(self, path: Path, *, write: bool) -> None:
        """A file that came from another folder of the disk still has the rights of that one. Give it those of this one."""
        name, left = self._name("write" if write else "read", path), _MOVED
        for folder, folders, files in os.walk(path):
            for entry in (*folders, *files):
                if (left := left - 1) < 0:
                    logger.info("%s has too many files to look at the rights of each", path)
                    return
                full = os.path.join(folder, entry)
                try:
                    if not os.path.islink(full) and not appcontainer.allowed(full, name):
                        appcontainer.allow(full, appcontainer.WRITE if write else appcontainer.READ, name)
                except OSError as error:
                    logger.debug("The rights of %s stay as they are: %s", full, why(error))
