"""What OMA Desktop tells the launcher, read from the environment it starts the agent with."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hermes_cli._startup_fast import project_root_str
from hermes_cli.oma_broker.protocol import (
    CONTROL_SOCKET, ENV_CA_FILE, ENV_FOLDER, ENV_GATE_PORT, ENV_INSTALL, ENV_NODE, ENV_PROXY_PORT, ENV_RUN_DIR, ENV_RUNTIME,
    ENV_SESSION_FILES, ENV_SHELL, ENV_STATE_DIR, ENV_TOOLS,
)
from hermes_platform.host.facts import os_family
from plugins.oma_session_sandbox.settings import SandboxError, _port


@dataclass(frozen=True, slots=True)
class DesktopSettings:
    run_dir: Path
    install: str
    gate_port: int
    proxy_port: int
    node: Path
    runtime: Path  # on Windows the program of PowerShell, which every command needs there
    ca_file: Path
    state_dir: Path
    session_files: Path
    tools: tuple[Path, ...] = ()
    folder: Path | None = None  # all that OMA has on this computer. Windows needs it

    @property
    def control_socket(self) -> Path:
        return self.run_dir / CONTROL_SOCKET


def read_settings(env: Mapping[str, str] | None = None) -> DesktopSettings:
    env = os.environ if env is None else env
    windows = os_family() == "win32"
    runtime, more = (ENV_SHELL, (ENV_FOLDER,)) if windows else (ENV_RUNTIME, ())
    names = (ENV_RUN_DIR, ENV_INSTALL, ENV_GATE_PORT, ENV_PROXY_PORT, ENV_NODE, runtime, ENV_CA_FILE, ENV_STATE_DIR, *more)
    if missing := [name for name in names if not env.get(name, "").strip()]:
        raise SandboxError(f"The session sandbox is on, but OMA did not set {', '.join(missing)}. Restart OMA.")
    install = env[ENV_INSTALL].strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", install):
        raise SandboxError(f"The session sandbox is set up wrong: {ENV_INSTALL} is not a valid name. Restart OMA.")
    files = env.get(ENV_SESSION_FILES, "").strip()
    paths = {name: Path(env[name].strip()) for name in (ENV_RUN_DIR, ENV_NODE, runtime, ENV_CA_FILE, ENV_STATE_DIR, *more)}
    paths[ENV_SESSION_FILES] = Path(files or Path(project_root_str()).resolve().parent / "oma" / "images" / "session")
    tools = tuple(Path(folder) for folder in env.get(ENV_TOOLS, "").split(os.pathsep) if folder.strip())
    for name, path in (*paths.items(), *((ENV_TOOLS, folder) for folder in tools)):
        if not path.is_absolute():
            raise SandboxError(f"The session sandbox is set up wrong: {name} is not a full path. Restart OMA.")
    gate_port, proxy_port = _port(env, ENV_GATE_PORT), _port(env, ENV_PROXY_PORT)
    assert gate_port and proxy_port  # neither is empty, and _port refused the rest
    return DesktopSettings(paths[ENV_RUN_DIR], install, gate_port, proxy_port, paths[ENV_NODE], paths[runtime],
                           paths[ENV_CA_FILE], paths[ENV_STATE_DIR], paths[ENV_SESSION_FILES], tools, paths.get(ENV_FOLDER))


def why(error: OSError) -> str:
    """For the text of a ``SandboxError``. Without the file: its name could have one of the words that must not be in there."""
    return error.strerror or str(error) or "the system gave no reason"


def check_files(settings: DesktopSettings) -> None:
    """Before a session waits for a place: without one of these it can't start, and then nothing of it runs."""
    session = settings.session_files
    runtime = settings.runtime if os_family() == "win32" else settings.runtime / "package.json"
    for path in (settings.node, runtime, settings.ca_file, session / "bin" / "oma-gate",
                 session / "lib" / "oma_client.py"):
        if not path.is_file():
            raise SandboxError(f"A part of OMA that keeps commands apart from your computer is missing: {path}. Install OMA again.")
