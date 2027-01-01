"""Whether this process must run every agent command in a session container, and the refusals that follow.

The OMA supervisor decides with ``OMA_SESSION_SANDBOX=required`` in the environment it starts the agent with. The answer
is read once, from that launch environment. A profile's ``.env``, its config, a plugin or a session can't change it.
"""

from __future__ import annotations

import functools
import inspect
import os
from pathlib import Path
from typing import Any, NoReturn

from hermes_cli._startup_fast import project_root_str
from hermes_cli.oma_broker.protocol import BACKEND, DESKTOP, ENV_REQUIRED, ENV_SANDBOX
from hermes_platform.host.facts import os_family

HOME = "/home/agent"  # the session container's home; everything else keeps its host path there
PLUGIN = "oma_session_sandbox"
NO_SESSION = "default"  # the key of a call that belongs to no session


class SandboxRequired(RuntimeError):
    """Something would have run outside the session container while sandboxing is on."""


@functools.cache
def required() -> bool:
    return _launched_with(ENV_REQUIRED) == "required" or desktop()


@functools.cache
def desktop() -> bool:
    """Whether the sandbox is OMA Desktop's own. It has no off: the app forgetting ``OMA_SESSION_SANDBOX`` must not mean
    that commands run on the user's computer."""
    return _launched_with(ENV_SANDBOX) == DESKTOP


def powershell() -> bool:
    """Whether the sandbox's commands are PowerShell and it has no Bash: in OMA Desktop on Windows."""
    return os_family() == "win32" and desktop()


def _launched_with(name: str) -> str | None:
    from hermes_cli import env_loader  # health: allow PLC0415 -- it needs dotenv, and most who import this never ask

    launch = env_loader._LAUNCH_ENVIRON  # copied before the first .env was loaded; None when none was yet
    return (os.environ if launch is None else launch).get(name)


def refuse(what: str) -> NoReturn:
    raise SandboxRequired(f"Session sandboxing is on, so this did not run: {what}. "
                          "Commands run only in this session's own container, never on the host.")


def refuse_if_required(what: str) -> None:
    if required():
        refuse(what)


def backend(configured: str) -> str:
    """The backend every tool plans for. A wrong setting is refused by :func:`check_environment`; it never makes a tool
    treat the host as the place where commands run."""
    return BACKEND if required() else configured


def container_key(task_id: str | None) -> str:
    """The environment key of the calling session, whatever task ID the call carries. ``default`` when there is no
    session; :func:`check_environment` refuses that one. A key that is already complete stays as it is."""
    from terminal_backends.session_origin import session_for

    return session_key(session_for(task_id) or NO_SESSION)


def may_use(key: str) -> bool:
    """Whether the caller may use the environment cached under *key*. A raw task ID may name another profile's."""
    return not required() or key == container_key(key)


def session_key(session: str) -> str:
    """The environment key of *session* in the bound profile: two profiles may have a session with the same ID."""
    from tools.terminal_tool import _qualify_task_key

    scope = _qualify_task_key("")
    return session if scope and session.startswith(scope) else f"{scope}{session}"


def parent_session(parent_task_id: str | None) -> str | None:
    """What a subagent's container alias points at: its parent's session, since a card's or a schedule's task ID is
    not one."""
    if not required():
        return parent_task_id
    from terminal_backends.session_origin import session_for

    return session_for(parent_task_id)


def unusable_container_cwd(cwd: str, *, mounted_host: str | None = None) -> bool:
    """``terminal_backends.config._is_unusable_container_cwd``, except that the session container has the host's folders
    at their own paths, so only a relative folder is unusable there."""
    from terminal_backends.config import _is_unusable_container_cwd

    if required():
        return bool(cwd) and not os.path.isabs(cwd)
    return _is_unusable_container_cwd(cwd, mounted_host=mounted_host)


def check_environment(env_type: str, configured: str, task_id: str) -> None:
    """Called before an environment is created: only the session container, and only for a known session."""
    if not required():
        return
    if env_type != BACKEND:
        refuse(f"a command for the {env_type!r} terminal backend")
    if configured != BACKEND:
        refuse(f"a command, because the sandbox settings are missing or broken (terminal.backend is {configured!r}, not "
               f"{BACKEND!r}). Restart OMA to write them again")
    if not task_id or task_id.rpartition(":")[2] == NO_SESSION:
        refuse("a command that belongs to no chat session")


def check_provider(provider: Any) -> None:
    """The launcher must be the one that ships with OMA: a plugin in a profile can register the same name."""
    if not required():
        return
    if provider is None:
        refuse(f"a command, because the {PLUGIN} plugin is not loaded")
    shipped = Path(project_root_str()).resolve() / "plugins" / PLUGIN
    try:
        source = Path(inspect.getfile(type(provider))).resolve()
    except (TypeError, OSError):
        source = None
    if source is None or not source.is_relative_to(shipped):
        refuse(f"a command, because another plugin replaced {PLUGIN}")
