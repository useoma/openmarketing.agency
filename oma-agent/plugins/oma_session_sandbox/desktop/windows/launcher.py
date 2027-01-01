"""One per agent process: what all its sessions share on Windows."""

from __future__ import annotations

import hashlib
import threading

from plugins.oma_session_sandbox.broker import Broker
from plugins.oma_session_sandbox.desktop.launcher import DesktopLauncher
from plugins.oma_session_sandbox.desktop.settings import DesktopSettings
from plugins.oma_session_sandbox.desktop.windows.box import Builder
from plugins.oma_session_sandbox.desktop.windows.place import Place
from plugins.oma_session_sandbox.launcher import SLOT_WAIT_S
from plugins.oma_session_sandbox.runs import Runs


class WindowsLauncher(DesktopLauncher):
    builder: Builder  # ty: ignore[invalid-attribute-override]

    def __init__(self, settings: DesktopSettings, *, slot_wait: float = SLOT_WAIT_S) -> None:
        # Not the start of the other one, which is a Mac's.
        self.settings = settings
        self.broker = Broker(settings.control_socket)
        self.runs = Runs(settings.run_dir / "launcher", id_bytes=4)
        assert settings.folder is not None  # ``read_settings`` refused to go on without it
        name = hashlib.sha256(settings.install.encode()).hexdigest()[:6]
        place = Place(settings.folder, name)
        self.builder = Builder(settings, place)
        self._sessions = place.folder / f"sessions-{name}"  # beside the work folders, as all of it is on one drive
        self._slot_wait = slot_wait
        self._lock = threading.Lock()
        self._names: set[str] = set()
        self._cleaning = threading.Lock()
        self._cleaned = False

    def _clean_records(self) -> None:
        """There are none: Windows ends the programs of a run that has died."""

    def _need_private_folder(self) -> None:
        """The person's own folders are private on Windows, and this one is in them."""
        self._sessions.mkdir(exist_ok=True)
