"""One session on Windows: its folders and the rights to them, its environment, its programs and its end."""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import sys
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from agent.memory_provider import spawn_context_thread
from hermes_platform.host.windows_program import program_bytes
from plugins.oma_session_sandbox.broker import Opened
from plugins.oma_session_sandbox.container import GATE
from plugins.oma_session_sandbox.desktop.box import _SAVES, BROKER_ADDRESS
from plugins.oma_session_sandbox.desktop.gate import Gate, Gates
from plugins.oma_session_sandbox.desktop.settings import DesktopSettings, why
from plugins.oma_session_sandbox.desktop.windows import appcontainer
from plugins.oma_session_sandbox.desktop.windows.commands import Commands
from plugins.oma_session_sandbox.desktop.windows.files import Files
from plugins.oma_session_sandbox.desktop.windows.place import Place
from plugins.oma_session_sandbox.desktop.windows.way import Way
from plugins.oma_session_sandbox.settings import SandboxError

logger = logging.getLogger(__name__)

_INSIDE = Path(__file__).with_name("session")
_NODE_FIRST = "node.cjs"  # Node asks for each folder above what it loads, so it has to be on the drive
_CLIENT = Path(__file__).parents[1] / "session"  # ``hermes`` and ``oma``, the same as on a Mac
_TOOLS = ("python", "node", "npm", "pnpm", "ripgrep", "ffmpeg", "git")
DRIVE, DRIVE_FOLDER = "OMA_DRIVE", "OMA_DRIVE_FOLDER"  # the session's letter for OMA's folder, and that folder's real name
#: What a program may hear of the computer. Nothing else of this process's environment: it has keys in it.
_SYSTEM = ("SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
           "PROCESSOR_IDENTIFIER", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "PUBLIC")


@dataclass(slots=True)
class Box:
    folder: Path
    opened: Opened = field(repr=False)
    gate: Gate = field(repr=False)
    place: Place = field(repr=False)
    commands: Commands = field(repr=False)
    files: Files = field(repr=False)
    way: Way = field(repr=False)
    environment: Mapping[str, str] = field(repr=False)
    broker_port: int = 0

    @property
    def session(self) -> str:
        return str(self.folder)

    @property
    def home(self) -> Path:
        return self.folder / "home"

    @property
    def temp(self) -> Path:
        return self.folder / "tmp"

    @property
    def scripts(self) -> Path:
        """What OMA has the session run. Its programs can read that and not change it."""
        return self.folder / "run"


class Builder:
    def __init__(self, settings: DesktopSettings, place: Place) -> None:
        self._settings, self.place = settings, place
        self._gates = Gates(settings.session_files / "bin" / "oma-gate", settings.gate_port, settings.proxy_port)

    def build(self, folder: Path, opened: Opened) -> Box:
        gate = self._gates.open(opened.web_token)
        undo = [lambda: self._close(gate)]
        try:
            container = appcontainer.container(_container(self._settings.install, folder))
            undo.append(lambda: self._forget(folder))
            tools, names = self._tools()
            rights = {*names, *self._folders(folder, container, opened)}
            bin_folder = self._commands(tools["python"])
            rights |= set(self.place.give(bin_folder))
            commands = Commands(f"oma-{folder.name}", container, sorted(rights))
            undo.append(commands.close)
            inside, home, python = self.place.inside, self.place.inside(folder / "home"), self.place.inside(tools["python"])
            bare = self._bare(folder)

            def serve(program: str):
                return commands.serve([python, "-I", "-S", "-B", inside(_INSIDE / program)], bare, home)

            relay = serve("inside.py")
            way = Way(gate, relay.source, relay.sink)
            undo.append(way.close)
            ports = way.wait_ready()
            files = Files(self.place, lambda: serve("files.py"))
            box = Box(folder, opened, gate, self.place, commands, files, way,
                      self._environment(bare, folder, opened, ports, tools, bin_folder), ports[0])
            spawn_context_thread(lambda: self._mend(opened), name="oma-session-rights").start()
            return box
        except BaseException as error:
            for step in reversed(undo):
                with suppress(OSError, SandboxError):
                    step()
            if isinstance(error, OSError):
                raise SandboxError(f"This session could not be started: {why(error)}.") from error
            raise

    def _mend(self, opened: Opened) -> None:
        for mount in opened.mounts:
            self.place.mend(Path(mount.path), write=mount.write)

    def running(self, box: Box) -> tuple[bool, bool]:
        works = box.gate.alive() and box.way.alive() and box.temp.is_dir() and box.home.is_dir()
        return works, works

    def renew_gate(self, box: Box, _origin: object) -> None:
        box.gate.renew(box.opened.web_token)

    def remove(self, box: Box) -> bool:
        """End the session and all its programs. False when something of it is left."""
        with suppress(SandboxError):
            box.way.close()
        box.files.close()
        ended = box.commands.close()
        self._close(box.gate)
        return self._forget(box.folder) and ended

    def remove_left(self, folder: Path) -> bool:
        """What a run that has died left behind. Its programs ended with it, as nobody had their group any more."""
        return self._forget(folder)

    def _close(self, gate: Gate) -> None:
        self._gates.close(gate)
        self._gates.free(gate.ports)  # no program of a session can reach them by itself, so they may be another one's at once

    def _forget(self, folder: Path) -> bool:
        appcontainer.forget(_container(self._settings.install, folder))
        remove_folder(folder)
        if folder.exists():
            logger.warning("The folder of session %s could not be removed. The next start tries again", folder.name)
        return not folder.exists()

    # --- what a session may use
    def _folders(self, folder: Path, container: str, opened: Opened) -> list[str]:
        """Make the session's own folders, and name the rights it needs for its folders."""
        for part in (folder, folder / "home", folder / "tmp", folder / "run"):
            part.mkdir(parents=True, exist_ok=True)
        for part, rights in (("home", appcontainer.WRITE), ("tmp", appcontainer.WRITE), ("run", appcontainer.READ)):
            appcontainer.allow(folder / part, rights, container)
        # Windows' own curl trusts whom Windows trusts, and not the file that ``CURL_CA_BUNDLE`` names.
        authorities = self.place.inside(self._settings.ca_file).replace("\\", "/")
        (folder / "home" / ".curlrc").write_text(f'cacert = "{authorities}"\nssl-revoke-best-effort\n', encoding="utf-8")
        names = [*self.place.way_to(folder / "home")]
        for mount in opened.mounts:
            names += self.place.give(Path(mount.path), write=mount.write)
        for path in (_INSIDE, _CLIENT, self._settings.session_files / "lib", self._settings.ca_file):
            names += self._readable(path, self.place.give)
        return [*names, *self._readable(self._settings.runtime.parent, self.place.give_programs)]

    def _readable(self, path: Path, give: Callable[[Path], tuple[str, ...]]) -> tuple[str, ...]:
        """In ``Program Files`` only an administrator can give rights, and there every container may read already."""
        try:
            return give(path)
        except PermissionError:
            return self.place.way_to(path)

    def _tools(self) -> tuple[dict[str, Path], list[str]]:
        """OMA's own programs by name, and the names of the rights to them."""
        from pm import installed_package, uv_launcher  # health: allow PLC0415 -- PM reads its lock file on import

        tools, places = {}, list(self._settings.tools)
        for name in _TOOLS:
            package = installed_package(name, allow_outdated=True)
            if package is not None and package.binary is not None:
                tools[name] = package.binary
                places.append(package.path)
        if (uv := uv_launcher("uv")) is not None:
            tools["uv"] = uv
            places.append(uv.parent)
        if "python" not in tools:
            tools["python"] = Path(sys._base_executable).resolve()  # ty: ignore[unresolved-attribute]
            places.append(tools["python"].parent)
        if "node" not in tools:
            tools["node"] = self._settings.node
            places.append(self._settings.node.parent)
        return tools, [name for place in dict.fromkeys(places) for name in self._readable(place, self.place.give_programs)]

    def _commands(self, python: Path) -> Path:
        """``hermes``, ``oma`` and ``python3``, which are the same for every session. Real programs, as others start them too."""
        folder = self.place.folder / "session-commands" / self._settings.install
        client, lib = self.place.inside(_CLIENT / "client.py"), self.place.inside(self._settings.session_files / "lib")
        run = f"import runpy, sys; sys.argv[:1] = [{client!r}, {lib!r}, {{!r}}]; runpy.run_path({client!r}, run_name='__main__')"
        again = ("import os, subprocess, sys\ntry: sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))\n"
                 "except KeyboardInterrupt: sys.exit(130)")
        for name, code in (("hermes", run.format("hermes")), ("oma", run.format("oma")), ("python3", again)):
            _put(folder / f"{name}.exe", program_bytes(code, python=self.place.inside(python), pip_of=python))
        _put(folder / _NODE_FIRST, (_INSIDE / "preload" / _NODE_FIRST).read_bytes())
        return folder

    # --- what a program finds
    def _bare(self, folder: Path) -> dict[str, str]:
        """What every program needs."""
        home, temp = self.place.inside(folder / "home"), self.place.inside(folder / "tmp")
        system = {name: os.environ[name] for name in _SYSTEM if os.environ.get(name)}
        return {
            **system, "HOME": home, "USERPROFILE": home, "HOMEDRIVE": home[:2], "HOMEPATH": home[2:],
            "APPDATA": f"{home}\\AppData\\Roaming", "LOCALAPPDATA": f"{home}\\AppData\\Local",
            "TEMP": temp, "TMP": temp, "TMPDIR": temp, "USERNAME": "agent", "USER": "agent", "LOGNAME": "agent",
            "PYTHONPATH": self.place.inside(_INSIDE / "preload"), "PYTHONUTF8": "1",  # else Python writes what it prints in the letters of the country
            DRIVE: self.place.drive, DRIVE_FOLDER: str(self.place.folder),
        }

    def _environment(self, bare: Mapping[str, str], folder: Path, opened: Opened, ports: tuple[int, int],
                     tools: Mapping[str, Path], commands: Path) -> dict[str, str]:
        """All of it. See ``box.py`` of the Mac for what the skills expect."""
        inside, home, proxy = self.place.inside, folder / "home", f"http://127.0.0.1:{ports[1]}"
        programs = [inside(path) for path in (
            commands, home / ".local", home / ".local" / "bin", *self._settings.tools, *(program.parent for program in tools.values()),
            self._settings.runtime.parent)]
        system = os.environ.get("SystemRoot", "C:\\Windows")
        places = [*programs, f"{system}\\System32", system, f"{system}\\System32\\Wbem"]
        direct = f"{GATE},localhost,127.0.0.1,::1"
        web = {"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy, "ALL_PROXY": proxy, "NO_PROXY": direct}
        trust = ("CURL_CA_BUNDLE", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE", "GIT_SSL_CAINFO")
        lasting = next((Path(mount.path) for mount in opened.mounts if mount.write and Path(mount.path).name == "saves"), None)
        return {
            **bare, "PATH": os.pathsep.join(dict.fromkeys(places)), **web, "NODE_USE_ENV_PROXY": "1",
            "NODE_OPTIONS": f"--require {json.dumps(inside(commands / _NODE_FIRST), ensure_ascii=False)}",
            **dict.fromkeys(trust, inside(self._settings.ca_file)), **({_SAVES: inside(lasting)} if lasting else {}),
            "NPM_CONFIG_PREFIX": inside(home / ".local"), "NPM_CONFIG_UPDATE_NOTIFIER": "false", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PRODUCER_MAX_WORKERS": "2", BROKER_ADDRESS: f"127.0.0.1:{ports[0]}",
            **self._git(),
            "POWERSHELL_TELEMETRY_OPTOUT": "1", "POWERSHELL_UPDATECHECK": "Off", "PSExecutionPolicyPreference": "Bypass",
        }


    def _git(self) -> dict[str, str]:
        """git goes by the real names of its folders, and no session sees ``C:\\`` itself. So git must not look above OMA's folder. To
        change a branch it also looks at each folder from ``C:\\`` down, unless the repository keeps its branches in the newer way."""
        return {"GIT_CEILING_DIRECTORIES": self.place.folder.as_posix(), "GIT_DEFAULT_REF_FORMAT": "reftable"}


def _container(install: str, folder: Path) -> str:
    """Windows takes 64 letters for it."""
    return f"OMA.{install[:40]}.{folder.name}"


def _put(path: Path, whole: bytes) -> None:
    """Write a file that other sessions may use just now, unless it is there already."""
    with suppress(FileNotFoundError):
        if path.read_bytes() == whole:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(f".{os.getpid()}")
    new.write_bytes(whole)
    try:
        new.replace(path)
    except PermissionError:  # it runs just now, for a session that began with it
        new.unlink()
        raise


def remove_folder(folder: Path) -> None:
    def again(remove, path: str, _error: BaseException) -> None:
        with suppress(OSError):  # a file that may only be read, as git has them
            os.chmod(path, stat.S_IWRITE)
            remove(path)

    shutil.rmtree(f"\\\\?\\{folder}", onexc=again)  # some programs make longer paths than Windows usually takes
