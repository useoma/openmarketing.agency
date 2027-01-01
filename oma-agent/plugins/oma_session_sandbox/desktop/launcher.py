"""One per agent process: what all its desktop sessions share."""

from __future__ import annotations

import hashlib
import itertools
import logging
import os
import secrets
import stat
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from hermes_platform.host.facts import os_family
from plugins.oma_session_sandbox.broker import Broker, Opened
from plugins.oma_session_sandbox.container import check_mounts
from plugins.oma_session_sandbox.desktop.box import Box, Builder
from plugins.oma_session_sandbox.desktop.records import Records
from plugins.oma_session_sandbox.desktop.settings import DesktopSettings, check_files, read_settings
from plugins.oma_session_sandbox.desktop.system import system
from plugins.oma_session_sandbox.launcher import SLOT_WAIT_S, Launcher, _end_an_idle_session
from plugins.oma_session_sandbox.runs import Lock, Runs
from plugins.oma_session_sandbox.settings import SandboxError

if TYPE_CHECKING:
    from terminal_backends.session_origin import Origin

logger = logging.getLogger(__name__)

MAX_AGENTS = 10  # that work on cards at once


class DesktopLauncher(Launcher):
    settings: DesktopSettings
    builder: Builder

    def __init__(self, settings: DesktopSettings, *, slot_wait: float = SLOT_WAIT_S) -> None:
        # Not the start of the other one, which looks for Docker.
        self.settings, self._system = settings, system()
        self.broker = Broker(settings.control_socket)
        self.runs = Runs(settings.run_dir / "launcher", id_bytes=4)
        self.builder = Builder(settings, self._system)
        self.records = Records(settings.state_dir, self.runs.id)
        # Not in OMA's own folder: its path has a space on a Mac, and many programs can't have that in their home.
        # Short, as programs that talk to each other through a file have room for 103 letters, and the temporary folder of a
        # Mac's user takes 56.
        name = hashlib.sha256(settings.install.encode()).hexdigest()[:6]
        self._sessions = Path(tempfile.gettempdir()).resolve() / f"oma-{name}"
        self._slot_wait = slot_wait
        self._lock = threading.Lock()
        self._names: set[str] = set()
        self._cleaning = threading.Lock()
        self._cleaned = False

    def slot(self, *, card: bool = False) -> Lock:
        check_files(self.settings)
        return self.runs.slot(_agents() + 1, self._slot_wait, card=card, make_room=_end_an_idle_session)

    def card_places(self) -> int:
        """The last place is never for a card, so a chat always gets one."""
        check_files(self.settings)
        usable = _agents()
        return usable - self.runs.others(usable)

    def build(self, opened: Opened, origin: Origin) -> Box:  # ty: ignore[invalid-method-override]
        self.clean_up()
        with self._lock:
            names = (f"{self.runs.id}-{number:02x}" for number in itertools.count(secrets.randbelow(256)))
            folder = self._sessions / next(name for name in names if name not in self._names and not (self._sessions / name).exists())
            self._names.add(folder.name)
        try:
            return self._build(folder, opened, origin)
        except BaseException:
            self._drop(folder)
            raise

    def renew(self, box: Box, opened: Opened, origin: Origin) -> Box:
        """A new box in the folder of the old one. What still runs of the old one could use it too, so then there is none."""
        if not self.builder.remove(box):
            raise SandboxError("A program that an earlier command left behind still runs and OMA can't end it, so this chat "
                               "runs no commands now. End that program or start a new chat.")
        return self._build(box.folder, opened, origin)

    def _build(self, folder: Path, opened: Opened, origin: Origin) -> Box:
        check_mounts(opened.mounts, origin)
        self._need_private_folder()
        box = self.builder.build(folder, opened)
        logger.info("Session sandbox %s is ready", folder.name)
        return box

    def remove(self, box: Box) -> None:  # ty: ignore[invalid-method-override]
        self.builder.remove(box)
        self._drop(box.folder)

    def _drop(self, folder: Path) -> None:
        """No session uses *folder* any more. When it is still there, something of it runs, and the next cleanup looks again."""
        with self._lock:
            self._names.discard(folder.name)
        if folder.exists():
            self._cleaned = False

    def clean_up(self) -> None:
        """End and remove what is left of the sessions of dead runs, and of this run's own that no chat uses."""
        with self._cleaning:
            if self._cleaned:
                return
            self._cleaned, done = True, False  # before the look: a session that ends meanwhile asks for another one
            try:
                self._clean_records()
                left = self._left_over()
                if left:
                    logger.info("Removing %d sessions left by earlier runs", len(left))
                done = all([self.builder.remove_left(folder) for folder in left])
            finally:
                if not done:
                    self._cleaned = False

    def _clean_records(self) -> None:
        self.records.clean_up(self.runs.alive)

    def _left_over(self) -> list[Path]:
        with self._lock:
            used = set(self._names)
        try:
            folders = list(self._sessions.iterdir())
        except FileNotFoundError:
            return []
        with self._lock:
            used |= self._names  # with those that began or ended since the first look
        runs = {folder: folder.name.partition("-")[0] for folder in folders if folder.name not in used}
        alive = {run: self.runs.alive(run) for run in set(runs.values()) if run != self.runs.id}
        return [folder for folder, run in runs.items() if not alive.get(run, False)]

    def _need_private_folder(self) -> None:
        self._sessions.mkdir(mode=0o700, exist_ok=True)
        info = self._sessions.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:  # windows-footgun: ok — system() refuses Windows
            raise SandboxError(f"The folder {self._sessions} belongs to someone else, so no session is put there.")


def _agents() -> int:
    """``kanban.max_in_progress`` of the main profile, which holds for the whole computer."""
    from hermes_cli.config_effective import RootConfigUnavailable, load_root_config  # health: allow PLC0415 -- it imports much

    try:
        kanban = load_root_config().get("kanban")
    except RootConfigUnavailable:  # this process only has the settings of its own profile
        kanban = None
    wanted = kanban.get("max_in_progress") if isinstance(kanban, dict) else None
    return min(MAX_AGENTS, wanted) if type(wanted) is int and wanted > 0 else MAX_AGENTS


_shared: DesktopLauncher | None = None
_shared_lock = threading.Lock()


def _kind() -> type[DesktopLauncher]:
    if os_family() != "win32":
        return DesktopLauncher
    from plugins.oma_session_sandbox.desktop.windows.launcher import WindowsLauncher  # health: allow PLC0415 -- only Windows can load it

    return WindowsLauncher


def launcher() -> DesktopLauncher:
    global _shared
    with _shared_lock:
        settings = read_settings()
        if _shared is None or _shared.settings != settings:
            _shared = _kind()(settings)
        return _shared
