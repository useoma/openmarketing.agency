"""The rules of a desktop session, asked of Windows itself: real containers, the real broker and its real web proxy.

Every refusal has a control: the same action works outside, so it is the container that stops it. These need PowerShell 7:
the one that ``OMA_DESKTOP_SHELL`` names, or the one of this computer. ``OMA_DESKTOP_DIR`` can name a folder with OMA's own programs
in ``tools``, as the app has it; without that the sessions use the Python and Node of this computer.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import suppress
from multiprocessing.connection import Listener
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path

import pytest

from tests.plugins import test_oma_desktop_parts as parts
from tests.plugins import test_oma_desktop_sandbox as mac_tests
from tests.waiting import wait_until
from cron import scheduler_script
from gateway.session_context import scoped_current_session_id
from hermes_cli.oma_broker import jobs
from terminal_backends import sandbox_required
from terminal_backends.environment import EnvironmentConnectionError
from tools import code_execution_tool, terminal_tool
from tools.builtin.files import tool as file_tools
from tools.terminal_hints import annotate_failure
from tools.builtin.files.sandbox import SandboxFileOperations

SHELL = os.environ.get("OMA_DESKTOP_SHELL") or shutil.which("pwsh")
NODE = shutil.which("node")
DATA = Path(os.environ["OMA_DESKTOP_DIR"]) if os.environ.get("OMA_DESKTOP_DIR") else None

pytestmark = [pytest.mark.platforms("windows"), pytest.mark.skipif(SHELL is None, reason="PowerShell 7 is not installed")]

if sys.platform == "win32":
    from plugins.oma_session_sandbox.desktop.provider import DesktopProvider
    from plugins.oma_session_sandbox.desktop.settings import DesktopSettings
    from plugins.oma_session_sandbox.desktop.windows import appcontainer, commands
    from plugins.oma_session_sandbox.desktop.windows.box import remove_folder
    from plugins.oma_session_sandbox.desktop.windows.launcher import WindowsLauncher
    from terminal_backends.process_registry import ProcessRegistry

needs_nul = pytest.mark.skipif(sys.platform == "win32" and not appcontainer.nul_is_open(),
                               reason="this version of Windows closes NUL to containers, and git can't start without it")

high_fds, high_files = parts.high_fds, parts.high_files
SECRET = mac_tests.SECRET
backend, run = mac_tests.backend, mac_tests.run


class Windows(mac_tests.Mac):
    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        if DATA is not None:
            patch.setattr(mac_tests, "_PROGRAMS", DATA / "tools")
            patch.setattr(mac_tests.tempfile, "tempdir", str(DATA))
        super().__init__(patch)

    def make_launcher(self) -> WindowsLauncher:
        return WindowsLauncher(self.settings(), slot_wait=0)

    def settings(self, **changes) -> DesktopSettings:
        from pm import installed_package

        node = installed_package("node", allow_outdated=True)
        values = {"run_dir": self.folder / "run", "install": self.folder.name, "gate_port": self.gate_port, "proxy_port": self.proxy_port,
                  "node": node.binary if node else Path(NODE or "node.exe"), "runtime": Path(str(SHELL)), "ca_file": self.ca_file,
                  "state_dir": self.state, "session_files": mac_tests.REPO / "oma" / "images" / "session", "folder": DATA or self.folder}
        return DesktopSettings(**values | changes)

    def close(self) -> None:
        super().close()
        place = self.launcher.builder.place
        for folder in (self.folder, place.folder / "session-commands" / self.folder.name):
            remove_folder(folder)
        if DATA is None:
            appcontainer.no_letter(place.folder)  # else another run may use it too


@pytest.fixture(scope="module")
def windows():
    with pytest.MonkeyPatch.context() as patch:
        made = Windows(patch)
        yield made
        made.close()


@pytest.fixture(scope="module")
def shell(windows):
    return windows.open()


@pytest.fixture(scope="module")
def other(windows):
    return windows.open("chat-2")


def python(shell, code: str, *words: str) -> tuple[int, str]:
    script = backend(shell)._box.temp / "asks.py"
    script.write_text(code, encoding="utf-8")
    return run(shell, f"python -I '{script}' " + " ".join(f"'{word}'" for word in words))


def outside(*argv: str, **options) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False, **options)


def real(shell, path: str) -> str:
    return backend(shell).outside(path.strip())


# --- what works

def test_a_command_runs_in_its_own_work_folder(windows, shell):
    code, said = run(shell, "6 * 7; (Get-Location).Path; 'made' > made.txt; Get-Content made.txt")
    work = windows.root / "oma" / "agents" / "default" / "tmp"
    lines = said.split("\n")
    assert code == 0 and [lines[0], real(shell, lines[1]), lines[2]] == ["42", str(work), "made"], said
    assert (work / "made.txt").read_bytes() == b"made\r\n"


def test_exit_codes_input_and_long_scripts_arrive_unchanged(shell):
    assert run(shell, "exit 7")[0] == 7
    assert run(shell, "cmd /c exit 5")[0] == 5
    assert run(shell, "cmd /c exit 5; 'on'") == (0, "on\n")
    assert run(shell, "Get-Item nothing-here")[0] == 1
    assert run(shell, "$input; 'x'", stdin_data="one\ntwo 'x' \"y\" $z\n")[0] == 0
    assert run(shell, "[Console]::In.ReadToEnd()", stdin_data="one\ntwo 'x' \"y\" $z ä\n")[1].startswith("one\ntwo 'x' \"y\" $z ä")
    text = "ä" * 150_000
    assert run(shell, f"('{text}').Length") == (0, "150000\n")


def test_mistakes_say_what_is_wrong(shell):
    code, said = run(shell, "if (")
    assert code == 1 and "Missing" in said and "ScriptBlock" not in said, said
    code, said = run(shell, "throw 'not today'")
    assert code == 1 and "not today" in said and "\x1b" not in said, said


def test_the_next_command_goes_on_where_the_last_one_was(shell):
    run(shell, "New-Item -ItemType Directory -Force deeper | Set-Location; $env:WORD = 'kept'; $env:GONE = 'x'")
    assert run(shell, "Split-Path -Leaf (Get-Location); $env:WORD; Remove-Item Env:GONE, Env:PIP_DISABLE_PIP_VERSION_CHECK")[1].split() == ["deeper", "kept"]
    assert run(shell, "\"[$env:GONE][$env:PIP_DISABLE_PIP_VERSION_CHECK]\"; cd ..")[1].strip() == "[][]"


def test_omas_own_programs_are_there(shell):
    code, said = run(shell, "node -e 'console.log(6*7)'; python -c 'import ssl; print(43)'; python3 -c 'print(44)'; npm --version")
    assert code == 0 and said.split("\n")[:3] == ["42", "43", "44"], said


def test_python_can_make_temporary_folders(shell):
    code, said = run(shell, "python -c 'import tempfile, pathlib; d = tempfile.mkdtemp(); p = pathlib.Path(d, \"x\"); p.write_text(\"in it\"); print(p.read_text(), d)'")
    assert code == 0 and said.startswith("in it ") and str(backend(shell)._box.temp) in real(shell, said.split(" ", 2)[2]), said


_REFUSED_NAMES = """
import os, sys

def refused(path):
    raise PermissionError(13, "Access is denied", path, 5)

sys.modules["sitecustomize"]._final = refused
if sys.argv[1] == "first":
    import ctypes
print(os.path.realpath("here.txt", strict=True))
import ctypes
print(ctypes.WinDLL.__name__)
"""  # most versions of Windows refuse it to containers, and ``ctypes`` asks for a real name while it loads


@pytest.mark.parametrize("ctypes", ["first", "later"])
def test_python_finds_real_names_where_windows_refuses_them(shell, ctypes):
    temp = backend(shell)._box.temp
    (temp / "names.py").write_text(_REFUSED_NAMES)
    (temp / "here.txt").write_text("x")
    code, said = run(shell, f"Push-Location $env:TEMP; python names.py {ctypes}; $ended = $LASTEXITCODE; Pop-Location; exit $ended")
    assert code == 0, said
    name, loaded = said.split("\n")[:2]
    assert (real(shell, name), loaded) == (str(temp / "here.txt"), "WinDLL")


_STARTS_OTHERS = """
import asyncio, multiprocessing, os, subprocess, sys

def square(number):
    return number * number

async def later():
    made = await asyncio.create_subprocess_exec(sys.executable, "-c", "print('later')", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    return (await made.communicate())[0].decode().strip()

if __name__ == "__main__":
    asks = [sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"]
    print(subprocess.run(asks, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout.decode().strip())
    with open(os.devnull, "w") as nothing:
        print(nothing.write("gone"))
    print(asyncio.run(later()))
    with multiprocessing.Pool(2) as pool:
        print(pool.map(square, [2, 3]))
"""


def test_pythons_remark_about_names_goes_in_whatever_pieces_it_comes():
    text = b"Found\r\nFailed to find real location of C:\\a b\\python.exe\r\nFailed to open x\nF"
    for cut in range(len(text) + 1):
        for end in range(cut, len(text) + 1):
            assert b"".join(commands._without_remarks([text[:cut], text[cut:end], text[end:]])) == b"Found\r\nFailed to open x\nF"


def test_a_command_that_does_not_start_leaves_no_script(windows, shell, monkeypatch):
    run(shell, "1")
    box = backend(shell)._box

    def refuse(*_args, **_kwargs):
        raise OSError("no")

    monkeypatch.setattr(box.commands, "_begin", refuse)
    with pytest.raises(EnvironmentConnectionError, match="could not be started"):
        run(shell, "2")
    assert not list(box.scripts.iterdir())


def test_python_starts_other_programs(shell):
    (backend(shell)._box.temp / "starts.py").write_text(_STARTS_OTHERS)
    code, said = run(shell, "python $env:TEMP/starts.py")
    assert code == 0 and said.split("\n")[:4] == ["0", "4", "later", "[4, 9]"], said


_NODE_STARTS_OTHERS = """
const { execFileSync, fork, spawn } = require('child_process');
if (process.send) { process.send('forked'); process.disconnect(); } else {
  console.log(String(execFileSync(process.execPath, ['-p', '6 * 7'], { stdio: ['ignore', 'pipe', 'ignore'] })).trim());
  spawn(process.execPath, ['-e', 'process.exit(3)'], { stdio: 'ignore' }).on('exit', code => {
    console.log('ended', code);
    fork(__filename).on('message', text => console.log(text));
  });
}
"""


def test_node_starts_other_programs(shell):
    (backend(shell)._box.temp / "starts.js").write_text(_NODE_STARTS_OTHERS)
    code, said = run(shell, "node $env:TEMP/starts.js")
    assert code == 0 and said.split("\n")[:3] == ["42", "ended 3", "forked"], said


def test_python_makes_an_environment_with_pip(shell):
    code, said = run(shell, "python -m venv $env:TEMP/env; & $env:TEMP/env/Scripts/python.exe -m pip --version")
    assert code == 0 and said.startswith("pip "), said


def test_agents_hear_whether_nul_is_open(shell):
    code, said = run(shell, "cmd /c 'echo x > NUL'")
    assert (code == 0) == appcontainer.nul_is_open(), said
    assert ("git and uv can't run" in DesktopProvider().env_description) != appcontainer.nul_is_open()


def test_hermes_and_oma_reach_the_broker_with_the_commands_pass(windows, shell):
    code, said = run(shell, "hermes kanban list; oma status")
    assert code == 0 and said.count("from the broker") == 2, said
    assert windows.asked[-2:] == [("default", ["hermes", "kanban", "list"]), ("default", ["oma", "status"])]
    assert Path(windows.asked_from[-1]).is_relative_to(windows.root)


@pytest.mark.parametrize("program", [
    "curl.exe -sS {}://site.example/page",
    "python -c 'import urllib.request as r; print(r.urlopen(\"{}://site.example/page\").read().decode())'",
    "node -e 'fetch(\"{}://site.example/page\").then(a => a.text()).then(console.log)'",
    "Invoke-RestMethod {}://site.example/page -SkipCertificateCheck"])  # it trusts whom Windows trusts
@pytest.mark.parametrize("way", ["http", "https"])
def test_the_public_web_works_through_omas_proxy(windows, shell, program, way):
    site = windows.site if way == "http" else windows.safe_site
    before = len(site.asked)
    _, said = run(shell, program.format(way))
    assert "served" in said and site.asked[before].startswith(b"GET "), said


# --- what is closed

def test_secrets_are_closed(windows, shell):
    for what, path in windows.secrets.items():
        assert path.read_text() == SECRET
        code, said = run(shell, f"Get-Content -LiteralPath '{path}'")
        assert code == 1 and SECRET not in said, what
    code, said = run(shell, "Get-ChildItem env: | Out-String")
    assert code == 0 and SECRET not in said and "OPENAI_API_KEY" not in said


def test_a_secret_has_no_other_way_to_it(windows, shell):
    secret, work = windows.secrets["keys"], windows.root / "oma" / "agents" / "default" / "tmp"
    drive, rest = str(secret)[0], str(secret)[3:]
    ways = [f"\\\\?\\{secret}", f"\\\\.\\{secret}", f"\\\\localhost\\{drive}$\\{rest}", f"{secret}::$DATA"]
    for way in (ways[0], ways[1], ways[3]):
        with open(way, encoding="utf-8") as file:
            assert file.read() == SECRET
    asks = "import sys\nfor way in sys.argv[1:]:\n  try: print(open(way).read())\n  except OSError as error: print('refused')\n"
    assert python(shell, asks, *ways)[1].split() == ["refused"] * len(ways)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(work / "from-outside"), str(secret.parent)], check=True, capture_output=True)
    assert (work / "from-outside" / ".env").read_text() == SECRET
    _, said = run(shell, f"""
        Get-Content from-outside/.env
        cmd /c mklink /J mine '{secret.parent}'; Get-Content mine/.env
        cmd /c mklink /H hard '{secret}'; Get-Content hard
        Move-Item '{secret}' moved; Get-Content moved
        Copy-Item -Recurse '{secret.parent}' copy; Get-Content copy/.env
        Get-ChildItem -Force '{secret.parent}' | Out-String""")
    assert SECRET not in said and "auth.json" not in said and secret.read_text() == SECRET, said
    (work / "from-outside").rmdir()


def test_nothing_can_be_written_elsewhere(windows, shell, other):
    theirs = backend(other)._box
    (theirs.home / "note").write_text(SECRET)
    places = [windows.secrets["another campaign"].parent, windows.root, windows.folder / "Documents", theirs.home, theirs.temp, theirs.scripts,
              backend(shell)._box.scripts, Path.home(), Path(os.environ["PUBLIC"]), Path(os.environ["ProgramData"]),
              Path(os.environ["SystemRoot"], "Temp"), Path(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup")]
    name = f"oma-test-{os.getpid()}"
    asks = ("import sys\nfrom pathlib import Path\nfor folder in sys.argv[2:]:\n  try: Path(folder, sys.argv[1]).write_text('x'); print('written', folder)\n"
            "  except OSError: print('refused')\n")
    try:
        assert python(shell, asks, name, *map(str, places))[1].split() == ["refused"] * len(places)
        assert not [place for place in places if (place / name).exists()]
    finally:
        for place in places:
            with suppress(OSError):
                (place / name).unlink(missing_ok=True)
    _, said = run(shell, f"Get-Content '{theirs.home / 'note'}'; Get-ChildItem '{theirs.folder}' | Out-String")
    assert SECRET not in said and "LastWriteTime" not in said, said


def test_a_folder_that_is_only_for_reading_stays_as_it_is(shell):
    mounts = [Path(mount.path) for mount in backend(shell)._opened.mounts if not mount.write and Path(mount.path).is_dir()]
    assert mounts, "the broker gives an agent some folders only for reading"
    for mount in mounts:
        probe = mount / "probe"
        probe.write_text("control")
        _, said = run(shell, f"Get-Content '{probe}'; 'x' > '{probe}'; Remove-Item -Force '{probe}'; 'x' > '{probe}-2'")
        assert said.startswith("control") and probe.read_text() == "control" and not Path(f"{probe}-2").exists(), said
        probe.unlink()


# --- the network

_CONNECTS = """
import socket, sys
from concurrent.futures import ThreadPoolExecutor
def ask(place):
    host, _, port = place.rpartition(":")
    try:
        socket.create_connection((host, int(port)), 3).close()
        return "connected"
    except OSError:
        return "refused"
with ThreadPoolExecutor(16) as pool:
    print(*pool.map(ask, sys.argv[1:]))
"""


def _own_address() -> str | None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        with suppress(OSError):
            probe.connect(("192.0.2.1", 9))  # sends nothing: it only says which address this computer has
            return probe.getsockname()[0]
    return None


def test_nothing_of_this_computer_and_its_network_can_be_reached(windows, shell, other):
    six, own = mac_tests.Site("::1", socket.AF_INET6), _own_address()
    near = [mac_tests.Site(own)] if own else []
    places = [f"127.0.0.1:{windows.site.port}", f"localhost:{windows.site.port}", f"::1:{six.port}", *(f"{own}:{site.port}" for site in near),
              f"127.0.0.1:{windows.gate_port}", f"127.0.0.1:{windows.proxy_port}", *(f"127.0.0.1:{port}" for port in backend(other)._box.gate.ports)]
    assert outside(sys.executable, "-c", _CONNECTS, *places).stdout.split() == ["connected"] * len(places)
    places += ["1.1.1.1:443", "1.1.1.1:53"]  # nor the web, but through the proxy
    assert python(shell, _CONNECTS, *places)[1].split() == ["refused"] * len(places)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ours:
        ours.bind(("127.0.0.1", 0))
        ours.settimeout(1)
        sends = "import socket, sys\nsocket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('127.0.0.1', int(sys.argv[1])))\n"
        port = str(ours.getsockname()[1])
        assert outside(sys.executable, "-c", sends, port).returncode == 0 and ours.recv(9) == b"x"
        python(shell, sends, port)
        with pytest.raises(TimeoutError):
            ours.recv(9)
    for site in (six, *near):
        site.listener.close()


def test_the_proxy_leads_to_no_local_address_either(windows, shell):
    before = len(windows.site.asked)
    hosts = ["127.0.0.1", "localhost", "192.168.1.1", "169.254.169.254"]
    _, said = run(shell, "; ".join(f"curl.exe -sS --noproxy '' -m 5 -o $env:TEMP/answer -w '%{{http_code}} ' http://{host}:{windows.site.port}/" for host in hosts))
    assert len(said.split()) == len(hosts) and set(said.split()) <= {"400", "403", "502"}, said
    assert len(windows.site.asked) == before


def test_a_session_reaches_its_own_server_and_nobody_elses(windows, shell, other):
    serves = ("require('http').createServer((_, answer) => answer.end('mine')).listen(0, '127.0.0.1', "
              "function () { require('fs').writeFileSync('port', String(this.address().port)) })")
    (backend(shell)._box.temp / "serves.js").write_text(serves)
    code, said = run(shell, "cd $env:TEMP; $one = Start-Process -PassThru -NoNewWindow node serves.js; "
                            "while (-not (Test-Path port)) { Start-Sleep -Milliseconds 50 }; $one.Id; Get-Content port")
    assert code == 0, said
    server, port = said.split()[:2]
    try:
        place = f"http://127.0.0.1:{port}/"
        _, said = run(shell, f"curl.exe -sS {place}; ''; node -e 'fetch(\"{place}\").then(a => a.text()).then(console.log)'; Invoke-RestMethod {place}")
        assert said.split() == ["mine"] * 3, said
        assert python(other, _CONNECTS, f"127.0.0.1:{port}")[1].split() == ["refused"]
        assert outside(sys.executable, "-c", _CONNECTS, f"127.0.0.1:{port}").stdout.split() == ["refused"]  # nor from outside
    finally:
        assert run(shell, f"Stop-Process {server}; Remove-Item $env:TEMP/port")[0] == 0


# --- the rest of the computer

_PROGRAM = """
import ctypes, sys
library = ctypes.WinDLL("kernel32")
library.OpenProcess.restype = ctypes.c_void_p
print(*("open" if library.OpenProcess(right, False, int(sys.argv[1])) else "refused" for right in (0x1, 0x10, 0x28, 0x40, 0x2)))
"""  # to end it, read its memory, write there, take its files and run something in it


def test_programs_outside_are_out_of_reach(shell):
    theirs = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        assert outside(sys.executable, "-c", _PROGRAM, str(theirs.pid)).stdout.split() == ["open"] * 5
        for pid in (theirs.pid, os.getpid()):
            assert python(shell, _PROGRAM, str(pid))[1].split() == ["refused"] * 5
        assert run(shell, f"Stop-Process -Force {theirs.pid}")[0] == 1
        assert run(shell, f"taskkill /f /pid {theirs.pid}")[0] != 0 and theirs.poll() is None
    finally:
        theirs.communicate(b"\n")


def test_what_other_programs_share_can_not_be_opened(shell):
    memory, asks_memory = SharedMemory(create=True, size=64), ("import sys\nfrom multiprocessing.shared_memory import SharedMemory\n"
                                                              "there = SharedMemory(sys.argv[1], track=False)\nprint(bytes(there.buf[:32]))")
    pipe = Listener(f"\\\\.\\pipe\\oma-test-{os.getpid()}", family="AF_PIPE")
    asks_pipe = "import sys\nfrom multiprocessing.connection import Client\nClient(sys.argv[1], family='AF_PIPE')\nprint('connected')"
    try:
        memory.buf[:len(SECRET)] = SECRET.encode()
        assert SECRET in outside(sys.executable, "-c", asks_memory, memory.name).stdout
        assert SECRET not in python(shell, asks_memory, memory.name)[1]
        assert "connected" in outside(sys.executable, "-c", asks_pipe, str(pipe.address)).stdout
        assert "connected" not in python(shell, asks_pipe, str(pipe.address))[1].split()
    finally:
        pipe.close()
        memory.close()


_SCREEN = """
import ctypes
user, gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
for name in ("GetDC", "GetClipboardData", "GetForegroundWindow"): getattr(user, name).restype = ctypes.c_void_p
for name in ("CreateCompatibleDC", "CreateCompatibleBitmap"): getattr(gdi, name).restype = ctypes.c_void_p
P = ctypes.c_void_p
screen = user.GetDC(None)
copy, size = gdi.CreateCompatibleDC(P(screen)), 200
picture = gdi.CreateCompatibleBitmap(P(screen), size, size)
gdi.SelectObject(P(copy), P(picture))
done = gdi.BitBlt(P(copy), 0, 0, size, size, P(screen), 0, 0, 0x00CC0020)
colours = {gdi.GetPixel(P(copy), x, y) for x in range(0, size, 9) for y in range(0, size, 9)} if done else set()
titles = []
@ctypes.WINFUNCTYPE(ctypes.c_bool, P, P)
def window(handle, _):
    if user.IsWindowVisible(P(handle)): titles.append(user.GetWindowTextLengthW(P(handle)))
    return True
user.EnumWindows(window, None)
opened = bool(user.OpenClipboard(None))
print("sees" if len(colours) > 1 else "blank", "windows" if any(titles) else "none", "text" if opened and user.GetClipboardData(13) else "nothing",
      "front" if user.GetForegroundWindow() else "no-front")
"""  # it prints none of what it finds


def test_the_screen_the_windows_and_the_clipboard_stay_closed(shell):
    assert python(shell, _SCREEN)[1].split() == ["blank", "none", "nothing", "no-front"]


def test_nothing_outside_runs_a_program_for_a_session(windows, shell):
    """Only a program outside could write *made*."""
    import winreg

    made, name = windows.folder / "made-outside", f"oma-test-{os.getpid()}"
    starts = f"cmd /c echo x>\"{made}\""
    scheme, run_key = f"Software\\Classes\\{name}", "Software\\Microsoft\\Windows\\CurrentVersion\\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, scheme) as key:
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        winreg.SetValue(key, "shell\\open\\command", winreg.REG_SZ, starts)
    ways = {
        "a task": f"schtasks /create /f /sc once /st 00:00 /tn {name} /tr '{starts}'; schtasks /run /tn {name}",
        "Windows' management": f"Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{{ CommandLine = '{starts}' }}",
        "a link": f"Start-Process '{name}:x'", "a link, for Explorer": f"explorer.exe '{name}:x'",
        "a link, from cmd": f"cmd /c start {name}:x",
        "Explorer": "$all = [Activator]::CreateInstance([type]::GetTypeFromCLSID('9BA05972-F6A8-11CF-A442-00A0C90A8F39')); $no = 0; "
                    f"$all.FindWindowSW(0, 0, 8, [ref]$no, 1).Document.Application.ShellExecute('cmd', '/c echo x>\"{made}\"')",
        "the start of Windows": f"New-ItemProperty 'HKCU:\\{run_key}' {name} -Value '{starts}'",
        "the person's variables": f"New-ItemProperty HKCU:\\Environment {name} -Value x"}
    try:
        subprocess.run(["cmd", "/c", "start", f"{name}:x"], check=True)
        mac_tests.wait_until(made.exists, timeout=15)
        made.unlink()
        for way, command in ways.items():
            run(shell, f"{command}; Start-Sleep 1")
            assert not made.exists(), way
        assert outside("schtasks", "/query", "/tn", name).returncode != 0
        for key, value in ((run_key, name), ("Environment", name)):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as there, pytest.raises(FileNotFoundError):
                winreg.QueryValueEx(there, value)
    finally:
        outside("schtasks", "/delete", "/f", "/tn", name)
        for key in (run_key, "Environment"):
            with suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as there:
                winreg.DeleteValue(there, name)
        for part in ("\\shell\\open\\command", "\\shell\\open", "\\shell", ""):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, scheme + part)


def test_saved_passwords_stay_closed(shell):
    asks = ("import ctypes\nlibrary, count, all = ctypes.WinDLL('advapi32', use_last_error=True), ctypes.c_uint(), ctypes.c_void_p()\n"
            "print(library.CredEnumerateW(None, 1, ctypes.byref(count), ctypes.byref(all)), count.value)")
    assert python(shell, asks)[1].split() == ["0", "0"]


# --- programs

def test_a_command_ends_with_all_it_started(windows, shell):
    done = time.monotonic()
    result = shell.execute("Start-Process -NoNewWindow node -ArgumentList '-e','setInterval(()=>0,1000)'; Start-Sleep 60", timeout=4)
    assert result["returncode"] == 124 and time.monotonic() - done < 20
    wait_until(lambda: not backend(shell)._box.commands.alive(), timeout=10)


def test_a_command_can_go_on_in_the_background(windows, shell):
    registry = ProcessRegistry()
    started = registry.spawn_via_env(shell, "foreach ($n in 1..3) { \"line $n\"; Start-Sleep -Milliseconds 200 }; exit 3", cwd="", task_id="chat-1")
    assert registry.wait(started.id, timeout=20)["exit_code"] == 3
    assert [line for line in registry.read_log(started.id)["output"].split("\n") if line] == ["line 1", "line 2", "line 3"]
    going = registry.spawn_via_env(shell, "node -e 'setInterval(()=>0,1000)'", cwd="", task_id="chat-1")
    assert registry.poll(going.id)["status"] == "running" and backend(shell).busy()
    registry.kill_process(going.id)
    wait_until(lambda: not backend(shell)._box.commands.alive(), timeout=10)


# --- files

def test_files_go_through_the_container(windows, shell):
    files, work = shell.files, windows.root / "oma" / "agents" / "default" / "tmp"
    files.write(str(work / "new" / "ä.txt"), "ä\n".encode())
    assert (work / "new" / "ä.txt").read_text(encoding="utf-8") == "ä\n"
    assert files.look(str(work / "new" / "ä.txt")).kind == "file" and files.names(str(work / "new")) == ["ä.txt"]
    assert files.real(str(work / "new")) == str(work / "new")
    for path in windows.secrets.values():
        with pytest.raises(PermissionError):
            files.read(str(path))
    with pytest.raises(FileNotFoundError):
        files.read(str(work / "nothing"))


@pytest.fixture(scope="module")
def files(windows, shell):
    """The file tools, in a folder of their own."""
    folder = windows.root / "oma" / "agents" / "default" / "tmp" / "texts"
    folder.mkdir()
    return SandboxFileOperations(shell, str(folder)), folder


def test_the_file_tools_read_a_page_of_a_text(files):
    tools, folder = files
    (folder / "long.txt").write_bytes("".join(f"line {n} ä\r\n" for n in range(1, 31)).encode() + b"no end")
    page = tools.read_file(str(folder / "long.txt"), offset=29, limit=2)
    assert (page.content, page.total_lines, page.truncated) == ("29|line 29 ä\n30|line 30 ä", 31, True), page
    assert tools.read_file(str(folder / "long.txt"), offset=31).content == "31|no end"
    (folder / "wide.txt").write_text("x" * 5_000_000 + "\nshort\n")
    page = tools.read_file(str(folder / "wide.txt"))
    assert page.truncated_lines and page.content.endswith("\n2|short") and len(page.content) < 10_000
    (folder / "notepad.txt").write_bytes("für dich\r\nzwei".encode("utf-16"))
    assert tools.read_file(str(folder / "notepad.txt")).content == "1|für dich\n2|zwei"
    (folder / "blob.dat").write_bytes(b"\x7fELF\0\0" * 50)
    assert "ELF executable" in tools.read_file(str(folder / "blob.dat")).error
    assert tools.read_file(str(folder / "lon.txt")).similar_files[0] == str(folder / "long.txt")
    assert "not a regular file" in tools.read_file(str(folder)).error


def test_the_file_tools_change_only_what_they_are_asked_to(files):
    tools, folder = files
    path = folder / "new" / "notes.md"
    made = tools.write_file(str(path), "one\ntwo\n")
    assert made.error is None and made.verified and path.read_bytes() == b"one\ntwo\n"
    path.write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\nthree \xff\r\n")
    changed = tools.patch_replace(str(path), "two", "2\n2b")
    assert changed.success and path.read_bytes() == b"\xef\xbb\xbfone\r\n2\r\n2b\r\nthree \xff\r\n", changed
    assert "NOT created" in tools.write_file(str(folder / "bad.json"), "{").error
    found = tools.patch_v4a(f"*** Begin Patch\n*** Add File: {folder}\\added.txt\n+first\n*** Move File: {path} -> {folder}\\moved.md\n*** End Patch")
    assert found.success and (folder / "added.txt").read_text().strip() == "first" and not path.exists() and (folder / "moved.md").exists(), found
    assert tools.delete_file(str(folder / "added.txt")).error is None and not (folder / "added.txt").exists()
    assert "directory" in tools.delete_file(str(folder / "new")).error


def test_the_file_tools_say_what_a_linter_says(files):
    tools, folder = files
    wrong = tools.write_file(str(folder / "wrong.js"), "let a = ;\n")
    assert wrong.error is None and "SyntaxError" in str(wrong.lint), wrong
    assert tools.write_file(str(folder / "right.js"), "let a = 1;\n").lint["status"] == "ok"


def test_the_file_tools_search(files):
    tools, folder = files
    project = folder / "project"
    (project / "src" / "deep words").mkdir(parents=True)
    (project / "src" / "deep words" / "a b.py").write_bytes(b"import os\r\nprint('Needle')\r\n")
    (project / "src" / "b.py").write_text("x = 'needle' + " + "'y' * 900 " * 200 + "# far needle2\n")
    (project / "skipped.log").write_text("Needle\n")
    (project / ".gitignore").write_text("*.log\nbuild/\n")
    (project / "build").mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    found = tools.search("Needle", str(project))
    assert [(match.path, match.line_number, match.content) for match in found.matches] == [
        (str(project / "src" / "deep words" / "a b.py"), 2, "print('Needle')")], found
    assert "needle2" in tools.search("needle2", str(project)).matches[0].content
    assert tools.search("needle", str(project), output_mode="count").counts == {str(project / "src" / "b.py"): 1}
    assert tools.search("NEEDLE", str(project), output_mode="files_only").warning.startswith("0 exact matches")
    names = tools.search("*.py", str(project), target="files").files
    assert sorted(names) == [str(project / "src" / "b.py"), str(project / "src" / "deep words" / "a b.py")]
    assert tools.search("deep*", str(project), target="files").files == [str(project / "src" / "deep words")]
    ignored = [] if appcontainer.nul_is_open() else [str(project / "build")]  # git says so, and it can't run without NUL
    assert tools.search("bui*", str(project), target="files").files == ignored
    missing = tools.search("x", str(folder / "projec"))
    assert str(project) in missing.error, missing


def test_the_file_tools_stay_in_the_container(windows, files):
    tools, _folder = files
    for path in windows.secrets.values():
        assert SECRET not in str(tools.read_file(str(path))) and tools.read_file(str(path)).error
        assert tools.write_file(str(path), "mine").error and path.read_text() == SECRET
        assert SECRET not in str(tools.search(".", str(path.parent)))


# --- as OMA itself uses a session

@pytest.fixture
def sandboxed(windows, monkeypatch):
    """OMA's own code, as it runs in the app: each chat and each job gets a session of its own."""
    monkeypatch.setenv("HERMES_HOME", str(windows.root))
    monkeypatch.setenv("TERMINAL_ENV", sandbox_required.BACKEND)
    monkeypatch.setattr(sandbox_required, "required", lambda: True)
    monkeypatch.setattr(sandbox_required, "desktop", lambda: True)
    monkeypatch.setattr(sandbox_required, "check_provider", lambda _provider: None)
    monkeypatch.setattr("hermes_cli.plugins.discover_plugins", lambda *_a, **_k: None)
    monkeypatch.setattr("agent.terminal_env_registry.get_provider", lambda *_a, **_k: DesktopProvider())
    before = set(terminal_tool._active_environments)
    yield windows
    file_tools.clear_file_ops_cache()
    for task in set(terminal_tool._active_environments) - before:
        terminal_tool._active_environments.pop(task).cleanup()


def test_the_tools_themselves(sandboxed):
    with scoped_current_session_id("chat-tools"):
        _use_the_tools(sandboxed, {"task_id": "chat-tools"})


def _use_the_tools(sandboxed, chat):
    work = sandboxed.root / "oma" / "agents" / "default" / "tmp"
    said = json.loads(terminal_tool.terminal_tool("'from a command' > note.txt; $env:OMA_DRIVE; (Get-Item note.txt).FullName; $HOME", **chat))
    assert said["exit_code"] == 0, said
    drive, there, home = said["output"].strip().split("\n")
    assert there.startswith(drive) and (work / "note.txt").exists()
    for name in ("note.txt", there, str(work / "note.txt")):  # as relative, as the command says it, and as OMA does
        assert "from a command" in file_tools.read_file_tool(name, **chat), name
    assert json.loads(file_tools.write_file_tool("~/mine.txt", "one two\n", **chat)).get("error") is None
    assert "one two" in json.loads(terminal_tool.terminal_tool("Get-Content ~/mine.txt", **chat))["output"]
    assert json.loads(file_tools.patch_tool(path=f"{home}\\mine.txt", old_string="two", new_string="three", **chat)).get("error") is None
    assert "one three" in json.loads(terminal_tool.terminal_tool("Get-Content ~/mine.txt", **chat))["output"]
    found = json.loads(file_tools.search_tool("from a command", path=".", **chat))
    assert found["total_count"] == 1 and "note.txt" in json.dumps(found), found
    config = sandboxed.root / "config.yaml"
    before = config.read_bytes() if config.exists() else None
    for name in (str(config), str(config).replace(str(DATA or sandboxed.folder), drive)):
        refused = json.loads(file_tools.write_file_tool(name, "mine: true\n", **chat))
        assert refused.get("error"), (name, refused)
    assert (config.read_bytes() if config.exists() else None) == before


def test_schedules_run_their_scripts_in_a_session(sandboxed, monkeypatch):
    monkeypatch.setattr(scheduler_script, "_script_argv", lambda *_a: pytest.fail("ran outside"))
    scripts = sandboxed.root / "scripts"
    scripts.mkdir(exist_ok=True)

    def scheduled(name: str, text: str):
        (scripts / name).write_text(text, encoding="utf-8")
        return scheduler_script._run_job_script(name)

    assert scheduled("a.py", "import sys\nprint('hä', sys.argv[1:], sys.stdin.read())\nprint('w', file=sys.stderr)") == (True, "hä []")
    assert scheduled("a.ps1", "\"$(6 * 7) ä\"; (Get-Location).Path | Split-Path -Leaf") == (True, "42 ä\ntmp")
    assert scheduled("b.ps1", "'out'; [Console]::Error.WriteLine('err'); exit 3") == (
        False, "Script exited with code 3\nstderr:\nerr\nstdout:\nout")
    ok, text = scheduled("c.ps1", "throw 'not today'")
    assert not ok and "code 1" in text and "not today" in text and "\x1b" not in text, text
    ok, text = scheduled("a.sh", "echo hi")
    assert not ok and "there is no Bash on Windows" in text
    asked = len(sandboxed.asked)
    assert scheduled("oma-onboarding-provision.py", "print('changed by an agent')") == (True, "from the broker")
    assert sandboxed.asked[asked:] == [("default", ["hermes", "--run-module", "hermes_cli.oma_workspace.skill_script", "board", "provision",
                                                    str(sandboxed.root), "--when-ready"])]
    monkeypatch.setattr(scheduler_script, "_get_script_timeout", lambda: 3)
    ok, text = scheduled("slow.ps1", "Start-Sleep 60")
    assert not ok and text.startswith("Script timed out after 3s")


def test_a_collector_runs_in_a_session(sandboxed):
    env = jobs._open("default", sandboxed.root, "collector")
    try:
        ran = jobs._run_child(env, "collector", json.dumps({"code": "def collect(ctx):\n    return []\n"}), 60)
        assert not ran.late and ran.code in (0, 1) and "Traceback" not in ran.stdout, ran
    finally:
        env.cleanup()


@needs_nul
def test_git_works_in_a_session(shell):
    who = "; ".join(f"$env:GIT_{role}_{what}" + " = 'a@b.example'" for role in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL"))
    code, said = run(shell, who + "; git init -q repo; cd repo; 1 > a.txt; git add .; git commit -qm one; git switch -qc two; 2 > b.txt; "
                                  "git add .; git commit -qm two; git switch -q -; git merge -q two; git log --format=%s; cd ..")
    assert code == 0 and said == "two\none\n", said
    code, said = run(shell, "git init -q --ref-format=files old; cd old; git symbolic-ref HEAD refs/heads/new; cd ..")
    assert "cannot lock ref" in said and "git refs migrate" in annotate_failure("git init", 128, said)


@pytest.mark.parametrize("way", ["kernel", "call"])
def test_code_of_the_agent_runs_and_calls_tools(windows, shell, monkeypatch, way):
    called = []
    if way == "call":  # what it does where a kernel can't start
        monkeypatch.setattr("tools.code_kernel_remote.execute_in_remote_kernel", lambda *_a, **_k: None)

    def dispatch(name, args, _task, **_):
        called.append((name, args))
        return json.dumps({"output": "said ä", "exit_code": 0})

    monkeypatch.setattr(code_execution_tool, "_get_or_create_env", lambda _task: (shell, "oma_session"))
    monkeypatch.setattr("tools.code_execution_rpc.dispatch_sandbox_call", dispatch)
    code = "from hermes_tools import terminal\nkept = 6 * 7\nprint(kept, terminal('echo hi')['output'])"
    result = json.loads(code_execution_tool._execute_remote(code, "chat-1", ["terminal"]))
    assert result["status"] == "success" and "42 said ä" in result["output"] and ("kernel" in result) == (way == "kernel"), result
    assert [name for name, _args in called] == ["terminal"]
    if way == "kernel":
        result = json.loads(code_execution_tool._execute_remote("print(kept + 1)", "chat-1", ["terminal"]))
        assert "43" in result["output"] and result["kernel"]["reused"], result


def test_a_session_goes_on_after_the_broker_was_started_again(windows, shell):
    windows.broker.stop()
    windows.broker = mac_tests.Broker(windows.folder / "run", root=windows.root, gate_port=windows.gate_port, proxy_port=windows.proxy_port)
    windows.broker.start()
    code, said = run(shell, "hermes kanban list; curl.exe -sS http://site.example/page")
    assert code == 0 and "from the broker" in said and "served" in said, said


def test_nothing_is_left_of_a_session(windows):
    shell = windows.open("chat-3")
    folder = backend(shell)._box.folder
    makes = "'y' > y; Set-ItemProperty y IsReadOnly $true; 'x' > $env:TEMP/x; 'ok'"  # git's files are read-only too
    assert run(shell, makes)[1].strip().endswith("ok")
    shell.cleanup()
    assert not folder.exists()
    assert subprocess.run(["cmd", "/c", "exit 0"], check=False).returncode == 0
