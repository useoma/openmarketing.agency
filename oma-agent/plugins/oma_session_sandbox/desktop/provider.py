"""The ``oma_session`` terminal backend of OMA Desktop, as Hermes sees it."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING

from agent.terminal_env_provider import TerminalEnvironment
from hermes_platform.host.facts import os_family
from plugins.oma_session_sandbox.desktop.backend import DesktopBackend
from plugins.oma_session_sandbox.desktop.launcher import DesktopLauncher, launcher
from plugins.oma_session_sandbox.desktop.settings import DesktopSettings, read_settings
from plugins.oma_session_sandbox.provider import SessionProvider, start_shell

if TYPE_CHECKING:
    from plugins.oma_session_sandbox.backend import SessionBackend
    from terminal_backends.session_origin import Origin


_MAC = ("a private sandbox of this session on the user's Mac (macOS: bash 3.2 and BSD tools such as sed, date "
        "and grep), with your work folders at their usual paths. Put temporary files in $TMPDIR: /tmp is closed, "  # no-tmp: ok — it is closed
        "so a here-document (<<) only works while you are in a folder that you can write to. For Node and "
        "git, cd to a work folder first: they fail in the folders around it. Also closed are the user's own "
        "files, programs and network. A server can only listen on 127.0.0.1, on the "
        "ports $OMA_LOCAL_PORTS (as in 20000-20015); port 0 gets a free one of these")
_WINDOWS = ("a private sandbox of this session on the user's Windows computer. Commands run in PowerShell 7, not in bash: write "
            "PowerShell ($env:NAME, Get-ChildItem, Select-String, $null, @'...'@ on lines of its own for long text; && and || work). "
            "There is no sed, awk, grep, head, tail, chmod, export or here-document (<<), and no bash, WSL or sudo. python, node, "
            "npm, pnpm, {programs} What a command sets in $env: and its folder stay for the next "
            "one, variables and functions don't. Examples in skills are for bash: write them in PowerShell. A skill's .sh file can't run. "
            "{hooks}Your work folders are also on the drive $env:OMA_DRIVE, where commands see them: both names "
            "of a path work. Put temporary files in $env:TEMP. The user's own files, programs and network are closed. A server can "
            "listen on 127.0.0.1")
_WITH_NUL = {"{programs}": "uv, git, rg, ffmpeg and curl.exe are there.", "{hooks}": "git's hooks can't either. "}
_WITHOUT_NUL = {"{programs}": "rg, ffmpeg and curl.exe are there. git and uv can't run: this version of Windows closes the NUL device to "
                              "sandboxes, and they need it. So don't try them, and don't write to NUL: send to $null what nobody "
                              "needs. For Python packages make an environment with python -m venv and use its pip. Get a repository "
                              "from the web as a zip file.", "{hooks}": ""}


@cache
def _description() -> str:
    if os_family() != "win32":
        return _MAC
    from plugins.oma_session_sandbox.desktop.windows.appcontainer import nul_is_open  # health: allow PLC0415 -- only Windows can load it

    text = _WINDOWS
    for name, words in (_WITH_NUL if nul_is_open() else _WITHOUT_NUL).items():
        text = text.replace(name, words)
    return text


class DesktopProvider(SessionProvider):
    display_name = "OMA session sandbox"
    default_cwd = "/"  # no session can work there, so each starts in its own work folder

    @property
    def env_description(self) -> str:  # ty: ignore[invalid-method-override]
        return _description()

    @property
    def env_probe(self) -> str:
        return "$PSVersionTable.OS; whoami; pwd" if os_family() == "win32" else ""

    @property
    def description(self) -> str:
        return "Run every command of a session in a sandbox of its own. OMA turns this on and off."

    def _settings(self) -> DesktopSettings:
        return read_settings()

    def _launcher(self) -> DesktopLauncher:
        return launcher()

    def _open(self, origin: Origin, kind: str, *, cwd: str, timeout: int, fixed_origin: bool) -> TerminalEnvironment:
        backend = _backend()(self._launcher(), origin, kind, fixed_origin=fixed_origin)
        shell = start_shell(backend, origin, kind, cwd=cwd, timeout=timeout, scratch=backend.scratch)
        shell._hermes_sandbox_home = backend.home  # ty: ignore[unresolved-attribute]  # each session has its own
        shell.open_stream = backend.open_stream  # ty: ignore[unresolved-attribute]
        # At a command's hard limit Hermes also ends whatever has its number. Here that is a number of the Mac and not of a
        # child of ours, so by then it can be another program's. The usual way ends only what the session's record proves.
        shell._kill_spawned_tree = shell._kill_process  # ty: ignore[unresolved-attribute]
        shell.chromium_has_proxy = True  # ty: ignore[unresolved-attribute]  # ``chromium`` there brings its own way to the web
        return shell


def _backend() -> Callable[..., SessionBackend]:
    if os_family() != "win32":
        return DesktopBackend
    from plugins.oma_session_sandbox.desktop.windows.backend import WindowsBackend  # health: allow PLC0415 -- only Windows can load it

    return WindowsBackend
