"""Only ``OMA_SANDBOX_BACKEND=desktop`` turns the desktop sandbox on. Without it, OMA is what it was."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_cli.oma_broker import caller_env
from hermes_cli.oma_broker.protocol import DESKTOP_ENV, Caller, Session
from hermes_cli.oma_campaigns import collector_child
from hermes_cli.oma_workspace.process import RUNTIME_ENV
from hermes_constants import LAUNCH_ONLY_ENV_KEYS
from plugins.oma_session_sandbox.desktop import system as system_module
from plugins.oma_session_sandbox.desktop.settings import check_files, read_settings
from plugins.oma_session_sandbox.settings import SandboxError

ROOT = Path(__file__).resolve().parents[2]
_REGISTER = """
import json, sys
from plugins import oma_session_sandbox
from terminal_backends import sandbox_required
found = []
class Context:
    def register_terminal_environment_provider(self, provider): found.append(type(provider).__name__)
    def register_hook(self, name, callback): found.append(name)
oma_session_sandbox.register(Context())
print(json.dumps([found, sandbox_required.required(), any(".desktop" in name for name in sys.modules)]))
"""


@pytest.mark.parametrize("env, found, required, loaded", [
    ({}, [], False, False),
    ({"OMA_SANDBOX_BACKEND": ""}, [], False, False),
    ({"OMA_SANDBOX_BACKEND": "docker"}, [], False, False),
    ({"OMA_DESKTOP": "1"}, [], False, False),
    ({"OMA_SESSION_SANDBOX": "required"}, ["SessionProvider", "on_session_start"], True, False),
    ({"OMA_SESSION_SANDBOX": "required", "OMA_SANDBOX_BACKEND": "Desktop"}, ["SessionProvider", "on_session_start"], True, False),
    ({"OMA_SANDBOX_BACKEND": "desktop"}, ["DesktopProvider", "on_session_start"], True, True),
    ({"OMA_SESSION_SANDBOX": "required", "OMA_SANDBOX_BACKEND": "desktop"}, ["DesktopProvider", "on_session_start"], True, True)])
def test_which_sandbox_there_is(env, found, required, loaded):
    clean = {name: value for name, value in os.environ.items() if not name.startswith("OMA_")}
    ran = subprocess.run([sys.executable, "-c", _REGISTER], cwd=ROOT, env={**clean, **env}, capture_output=True, text=True,
                         timeout=60, check=True)
    assert json.loads(ran.stdout.splitlines()[-1]) == [found, required, loaded]


def test_the_settings_reach_every_process_and_no_profile_can_change_them():
    assert set(DESKTOP_ENV) <= LAUNCH_ONLY_ENV_KEYS
    assert set(DESKTOP_ENV) <= set(RUNTIME_ENV) and set(DESKTOP_ENV) <= set(caller_env._FROM_BROKER)


def test_a_command_of_the_broker_has_the_mark_of_this_start(monkeypatch, tmp_path):
    """After a crash, the app ends only what has it. This is a real child with the environment that the broker gives it."""
    monkeypatch.setenv("OMA_DESKTOP_RUN", "a-mark")
    code = ("import sys; from pathlib import Path; from types import SimpleNamespace as Some\n"
            "from plugins.oma_session_sandbox.desktop.records import Records\n"
            "Records(Path(sys.argv[1]), 'run').write('one', Some(pid=200, started=1), 'render', Some(profile='p', task_id=None), None)")
    session = Session("s1", "p", tmp_path, "default", "", "", "")
    ran = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, env=caller_env.environment(Caller(session, "task", "p1"), None),
                         capture_output=True, text=True, timeout=60, check=False)
    assert ran.returncode == 0, ran.stderr
    assert json.loads((tmp_path / "commands" / "run-one.json").read_text())["run"] == "a-mark"


@pytest.mark.parametrize("env, address", [({}, ["oma-gate", 8080]), ({"OMA_BROKER_ADDRESS": "127.0.0.1:50123"}, ["127.0.0.1", 50123])])
def test_a_collector_finds_the_sessions_way_to_the_broker(env, address):
    code = "import json; from hermes_cli.oma_campaigns.collector_child import _broker; print(json.dumps(_broker()))"
    clean = {name: value for name, value in os.environ.items() if name != "OMA_BROKER_ADDRESS"}
    ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**clean, **env}, capture_output=True, text=True, timeout=60,
                         check=True)
    assert json.loads(ran.stdout) == address


@pytest.mark.parametrize("address", ["127.0.0.1", ":50123", "127.0.0.1:", "127.0.0.1:web", "127.0.0.1:70000"])
def test_a_collector_says_which_setting_is_wrong(monkeypatch, address):
    monkeypatch.setenv("OMA_BROKER_ADDRESS", address)
    with pytest.raises(ConnectionError, match="OMA_BROKER_ADDRESS must be"):
        collector_child.Tools(["inbox"]).call("inbox", "list_x", {})


def _env(folder: Path) -> dict[str, str]:
    return {"OMA_BROKER_DIR": str(folder), "OMA_INSTALL_ID": "here", "OMA_BROKER_GATE_PORT": "7001", "OMA_BROKER_PROXY_PORT": "7002",
            "OMA_DESKTOP_NODE": f"{folder}/node", "OMA_DESKTOP_CA_FILE": f"{folder}/ca.pem", "OMA_DESKTOP_STATE_DIR": f"{folder}/state",
            **({"OMA_DESKTOP_SHELL": f"{folder}/pwsh.exe", "OMA_DESKTOP_DIR": str(folder)} if sys.platform == "win32" else
               {"OMA_DESKTOP_SRT": f"{folder}/srt"})}


def test_a_missing_or_wrong_setting_is_named(tmp_path):
    env = _env(tmp_path)
    settings = read_settings(env)
    assert settings.tools == () and settings.session_files == ROOT.parent / "oma" / "images" / "session"
    for name in env:
        with pytest.raises(SandboxError, match=name):
            read_settings({**env, name: ""})
    for name, value in (("OMA_DESKTOP_NODE", "node"), ("OMA_DESKTOP_TOOLS", "/a:b"), ("OMA_BROKER_GATE_PORT", "x"), ("OMA_INSTALL_ID", "../x")):
        with pytest.raises(SandboxError, match=name):
            read_settings({**env, name: value})
    with pytest.raises(SandboxError, match="missing"):
        check_files(settings)


def test_another_system_runs_no_command(monkeypatch):
    monkeypatch.setattr(system_module, "os_family", lambda: "win32")
    with pytest.raises(SandboxError, match="runs none"):
        system_module.system()
