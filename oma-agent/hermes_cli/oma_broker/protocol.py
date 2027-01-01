"""The types and names every part of the session sandbox shares.

The launcher (``plugins/oma_session_sandbox``) opens sessions and passes on the control socket. The stand-in
commands in the session container send requests with a pass through the gate. The broker checks each request
against one table of allowed commands and hands it to one handler.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any, Literal, Protocol

#: ``terminal.backend`` name of the session sandbox.
BACKEND = "oma_session"

# Set by the OMA supervisor for the agent services and the broker, never by a profile.
ENV_REQUIRED = "OMA_SESSION_SANDBOX"  # "required" while the switch is on; anything else means off
ENV_RUN_DIR = "OMA_BROKER_DIR"  # private directory (0700) with both sockets, passes and approvals
ENV_IMAGE = "OMA_SESSION_IMAGE"  # image reference pinned by digest, or an image ID in development
ENV_INSTALL = "OMA_INSTALL_ID"  # names this install in container labels
ENV_MEMORY = "OMA_SESSION_MEMORY_MB"  # the owner's memory limit for each session container; unset for the default
ENV_GATE_PORT = "OMA_BROKER_GATE_PORT"  # loopback TCP port of the gate listener where sockets can't be mounted (macOS)
ENV_PROXY_PORT = "OMA_BROKER_PROXY_PORT"  # the same for the web proxy
ENV_HOST_KEY_FILE = "OMA_BROKER_HOST_KEY_FILE"  # the broker's key for the host service

# The same from OMA Desktop, which has no Docker.
ENV_SANDBOX = "OMA_SANDBOX_BACKEND"
DESKTOP = "desktop"  # the only value of ENV_SANDBOX with a meaning. It also turns the sandbox on
ENV_NODE = "OMA_DESKTOP_NODE"  # Node 24 or later
ENV_RUNTIME = "OMA_DESKTOP_SRT"  # the folder of @anthropic-ai/sandbox-runtime, on a Mac
ENV_SHELL = "OMA_DESKTOP_SHELL"  # PowerShell 7, on Windows. That has the sandbox itself, but no shell for the agents
ENV_FOLDER = "OMA_DESKTOP_DIR"  # all that OMA has on this computer
ENV_CA_FILE = "OMA_DESKTOP_CA_FILE"  # certificates for the web: a session can't ask the system's own store
ENV_STATE_DIR = "OMA_DESKTOP_STATE_DIR"  # gets a small file for each running command
ENV_SESSION_FILES = "OMA_DESKTOP_SESSION_FILES"  # optional: what oma/images/session has in the source tree
ENV_TOOLS = "OMA_DESKTOP_TOOLS"  # optional: more folders with programs for sessions, such as git and ffprobe
ENV_RUN = "OMA_DESKTOP_RUN"  # the app's mark for this start of OMA: after a crash it ends only what has it
#: What a process of OMA hands on to the ones it starts. One that lost these would run no command.
DESKTOP_ENV = ("OMA_DESKTOP", ENV_FOLDER, ENV_SANDBOX, ENV_NODE, ENV_RUNTIME, ENV_SHELL, ENV_CA_FILE, ENV_STATE_DIR,
               ENV_SESSION_FILES, ENV_TOOLS, ENV_RUN)
#: What every program needs on Windows: without these it opens no socket and finds no temporary folder. None is a secret.
SYSTEM_ENV = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
              "PROGRAMDATA", "PROGRAMFILES", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "USERNAME", "TEMP", "TMP") if os.name == "nt" else ()

CONTROL_SOCKET = "control.sock"  # launcher only; never mounted into any container
GATE_SOCKET = "gate/broker.sock"  # ``gate/`` alone is mounted into the gate container on Linux
PROXY_SOCKET = "gate/proxy.sock"

# Inside a session container.
PASS_ENV = "OMA_PASS"
BROKER_URL = "http://oma-gate:8080"
PROXY_HOST = "oma-gate:3128"

RUN_PATH = "/v1/run"
CAMOFOX_PREFIX = "/camofox"

MAX_REQUEST = 256 * 1024 * 1024  # one request with its file contents
MAX_OUTPUT = 64 * 1024 * 1024

Turn = Literal["owner", "oma", "schedule", "task"]
Role = Literal["default", "maintenance", "campaign"]
Kind = Literal["agent", "schedule", "collector"]


@dataclass(frozen=True, slots=True)
class Session:
    """One container's owner, as the launcher opened it."""

    id: str
    profile: str
    home: Path  # the profile's Hermes home on the host
    role: Role
    campaign_id: str | None
    agent_role: str | None  # orchestrator, publisher, analyst, ... of a campaign agent
    chat_session_id: str
    web: Literal["public", "public+apps", "none"] = "public"
    kind: Kind = "agent"


@dataclass(frozen=True, slots=True)
class Caller:
    """Who sent one request. Built from the pass alone, never from anything the request says."""

    session: Session
    turn: Turn
    pass_id: str
    task_id: str | None = None
    subagent: bool = False
    actor: str | None = None  # "Name (channel)" of the owner in an owner turn

    @property
    def owner_turn(self) -> bool:
        return self.turn == "owner" and not self.subagent and self.session.role == "default"


@dataclass(frozen=True, slots=True)
class Request:
    """One stand-in command. ``files`` holds contents the stand-in read inside the container."""

    program: Literal["hermes", "oma"]
    argv: tuple[str, ...]
    cwd: str
    stdin: bytes = field(default=b"", repr=False)
    files: Mapping[str, FilePart] = field(default_factory=dict, repr=False)


@dataclass(frozen=True, slots=True)
class FilePart:
    """A regular file (``data``) or a folder (``entries``: relative path to contents). Links are never sent."""

    data: bytes | None = field(default=None, repr=False)
    entries: Mapping[str, bytes] | None = field(default=None, repr=False)
    missing: bool = False


# What a handler yields. The server writes each one as one JSON line; ``Exit``, ``Need`` and ``Exec`` end the answer.
@dataclass(frozen=True, slots=True)
class Output:
    stream: Literal["stdout", "stderr"]
    data: bytes


@dataclass(frozen=True, slots=True)
class WriteFile:
    """A result file the stand-in saves inside the container, at a path the caller named."""

    path: str
    data: bytes = field(repr=False)
    mode: int = 0o644


@dataclass(frozen=True, slots=True)
class Need:
    """The command names files the broker needs: the stand-in reads them and sends the request again."""

    paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Exec:
    """The stand-in runs this program inside the container (``app-login run``) and hides ``mask`` in its output."""

    argv: tuple[str, ...]
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    mask: tuple[str, ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True)
class Exit:
    code: int


Event = Output | WriteFile | Need | Exec | Exit


class Refused(Exception):
    """The broker's answer to a request it won't run. The text is shown to the agent, so it says what to do instead."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


Handler = Callable[[Caller, Request], Iterator[Event]]


@dataclass(frozen=True, slots=True)
class Rule:
    """One allowed command: the argv words it starts with, who may run it and which handler does.

    ``words`` is matched after the program name and global options are normalised, for example
    ``("--run-module", "hermes_cli.oma_campaigns", "plan-save")`` or ``("kanban", "show")``.
    ``check`` gets ``table.Args`` and raises ``Refused`` for arguments the rule doesn't allow. An option the rule doesn't list is refused.
    """

    program: Literal["hermes", "oma"]
    words: tuple[str, ...]
    handler: Handler
    allow: Callable[[Caller], bool]
    options: frozenset[str] = frozenset()  # every option it accepts, such as ``--json``
    values: frozenset[str] = frozenset()  # the options above that take a value
    files: frozenset[str] = frozenset()  # value options (``--file``) or positionals (``@0``) that name a file or folder
    outputs: frozenset[str] = frozenset()  # value options naming a file the command writes
    positionals: int | None = 0  # how many it accepts; None for any number
    owner_turn: bool = False
    approval: bool = False  # waits for the owner's click on this exact request
    secret_output: bool = False  # output holds a secret the caller may have: never logged
    check: Callable[[Caller, Any], None] | None = None
    help: str = ""


class RuleSource(Protocol):
    """Every module in ``oma_broker/commands/`` exposes ``rules()``; ``table.py`` joins them."""

    def rules(self) -> list[Rule]: ...
