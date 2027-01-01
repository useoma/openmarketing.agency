"""The rules of a desktop session, asked of macOS itself: real sandboxes, the real broker and its real web proxy.

Every refusal has a control: the same action works outside, so it is the sandbox that stops it. How programs are ended is in
``test_oma_desktop_programs.py``, without a real signal. These need the package that the app ships (see ``RUNTIME``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from terminal_backends import streams
from terminal_backends.session_origin import Origin
from tests.plugins import test_oma_desktop_parts as parts
from tests.waiting import wait_until

REPO = Path(__file__).resolve().parents[3]
_PACKAGE = Path("node_modules", "@anthropic-ai", "sandbox-runtime")
RUNTIME = next((path for path in (Path(os.environ.get("OMA_DESKTOP_SRT") or REPO / "none"),
                                  REPO / "oma-desktop" / "packaging" / "sandbox-runtime" / _PACKAGE,
                                  REPO / "oma-desktop" / _PACKAGE) if (path / "package.json").is_file()), None)

pytestmark = [pytest.mark.platforms("macos"),
              pytest.mark.skipif(RUNTIME is None, reason="run `npm ci` in oma-desktop/packaging/sandbox-runtime first")]

if sys.platform in ("darwin", "win32"):  # the Windows tests have the same world
    import hermes_cli.oma_broker as broker_package
    from agent.terminal_env_provider import ShellScript
    from hermes_cli.oma_broker import addresses, audit, webproxy
    from hermes_cli.oma_broker.protocol import Exit, Output
    from hermes_cli.oma_broker.server import Broker
    from plugins.oma_session_sandbox.desktop import backend as backend_module
    from plugins.oma_session_sandbox.desktop import box as box_module
    from plugins.oma_session_sandbox.desktop import launcher as launcher_module
    from plugins.oma_session_sandbox.desktop import provider as provider_module
    from plugins.oma_session_sandbox.desktop.launcher import DesktopLauncher
    from plugins.oma_session_sandbox.desktop.settings import DesktopSettings
    from plugins.oma_session_sandbox.settings import SandboxError

high_fds, high_files = parts.high_fds, parts.high_files
SECRET = "the-owners-secret"
PUBLIC = "93.184.216.34"
_PROGRAMS = Path(sys._base_executable).resolve().parents[2]  # where OMA's package manager put them, this Python too
_TOOLS = tuple(Path(folder) for folder in os.environ.get("OMA_DESKTOP_TOOLS", "").split(os.pathsep) if folder)  # headless Chromium


class Site(threading.Thread):
    """A small web server on this Mac. It keeps the first line of each request."""

    def __init__(self, host: str = "127.0.0.1", family: int = socket.AF_INET, path: Path | None = None, tls: ssl.SSLContext | None = None) -> None:
        super().__init__(daemon=True)
        self.tls = tls
        self.asked: list[bytes] = []
        if path is not None:
            self.listener = socket.socket(socket.AF_UNIX)
            self.listener.bind(str(path))
            self.listener.listen()
        else:
            self.listener = socket.create_server((host, 0), family=family)
            self.port = self.listener.getsockname()[1]
        self.start()

    def run(self) -> None:
        while True:
            try:
                peer, _ = self.listener.accept()
            except OSError:
                return
            with peer:
                peer.settimeout(5)
                try:
                    if self.tls is not None:
                        peer = self.tls.wrap_socket(peer, server_side=True)
                    self.asked.append(peer.recv(65536).partition(b"\r\n")[0])
                    peer.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\nConnection: close\r\n\r\nserved")
                except OSError:
                    pass


def _certificates(folder: Path) -> tuple[Path, ssl.SSLContext]:
    """An authority that only sessions of this test know, and what "site.example" has from it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def make(name: str, by: tuple | None):
        key, subject = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now, (issuer, signer) = datetime.now(UTC), by or (subject, key)
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2))
                .add_extension(x509.BasicConstraints(ca=by is None, path_length=None), critical=True)
                .add_extension(x509.KeyUsage(True, False, False, False, False, by is None, by is None, False, False), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()), critical=False)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False).sign(signer, hashes.SHA256()))
        return subject, key, cert.public_bytes(serialization.Encoding.PEM)

    folder.mkdir()
    subject, key, authority = make("authority.example", None)
    _, own, cert = make("site.example", (subject, key))
    (folder / "ca.pem").write_bytes(authority)
    (folder / "site.pem").write_bytes(cert + own.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "site.pem")
    return folder / "ca.pem", context


def outside(*argv: str, **options) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False, **options)


def _free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as taken:
        return taken.getsockname()[1]


class Mac:
    """One OMA: its folder with secrets, two campaigns, a broker, and an agent process with its sessions."""

    def __init__(self, patch: pytest.MonkeyPatch, temp: Path | None = None) -> None:
        """The sessions get their folders in *temp*, or in a folder of its own."""
        # The name of a socket may have 104 characters, and some temporary folders are long.
        short = None if sys.platform == "win32" or len(tempfile.gettempdir()) < 60 else "/tmp"  # no-tmp: ok — see above
        self.folder = Path(tempfile.mkdtemp(prefix="oma-d-", dir=short)).resolve()
        self.patch, self.root = patch, self.folder / "OMA data" / ".oma" / "agent"  # as on a Mac, with a space
        self.temp, self.state = temp or self.folder / "t", self.folder / "state"
        for folder in (self.root, self.temp, self.root / "profiles" / "other", self.folder / "Documents"):
            folder.mkdir(parents=True, exist_ok=True)
        self.secrets = {
            "keys": self.root / ".env", "sign-ins": self.root / "auth.json", "sessions database": self.root / "state.db",
            "cards database": self.root / "kanban.db", "the app's key": self.root.parent / "keys" / "api.key",
            "saved browser": self.root.parent / "camofox" / "profiles" / "cookies.sqlite",
            "another campaign": self.root / "oma" / "agents" / "other" / "tmp" / "plan.md",
            "another agent's keys": self.root / "profiles" / "other" / ".env",
            "the owner's document": self.folder / "Documents" / "diary.txt"}
        for path in self.secrets.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(SECRET)
        patch.setenv("HERMES_HOME", str(self.root))
        patch.setenv("HERMES_RUNTIME_DIR", str(_PROGRAMS))
        patch.setenv("OPENAI_API_KEY", SECRET)
        patch.setattr(tempfile, "tempdir", str(self.temp))
        self.asked: list[tuple[str, list[str]]] = []
        self.asked_from: list[str] = []

        def run(caller, request):
            self.asked.append((caller.session.profile, [request.program, *request.argv]))
            self.asked_from.append(request.cwd)
            return iter([Output("stdout", b"from the broker\n"), Exit(0)])

        table = SimpleNamespace(run=run)
        patch.setitem(sys.modules, "hermes_cli.oma_broker.table", table)
        patch.setattr(broker_package, "table", table, raising=False)
        self.site = Site()  # what "a public address" leads to
        self.ca_file, tls = _certificates(self.folder / "certificates")
        self.safe_site = Site(tls=tls)
        patch.setattr(addresses, "public_address", lambda: None)  # it would ask a service on the web
        patch.setattr(webproxy, "_lookup", lambda host, port: [ip_address(PUBLIC)] if host == "site.example" else [])
        dial = webproxy._dial

        async def to_site(address, port):
            site = self.safe_site if port == 443 else self.site
            return await dial(ip_address("127.0.0.1"), site.port) if str(address) == PUBLIC else await dial(address, port)

        patch.setattr(webproxy, "_dial", to_site)
        self.gate_port, self.proxy_port = _free_port(), _free_port()
        self.broker = Broker(self.folder / "run", root=self.root, gate_port=self.gate_port, proxy_port=self.proxy_port)
        self.broker.start()
        self.launcher = self.make_launcher()
        patch.setattr(provider_module, "launcher", lambda: self.launcher)
        self.shells: list = []

    def make_launcher(self) -> DesktopLauncher:
        return DesktopLauncher(self.settings(), slot_wait=0)

    def settings(self, **changes) -> DesktopSettings:
        from pm import installed_package

        node = installed_package("node", allow_outdated=True)
        assert node is not None and RUNTIME is not None
        values = {"run_dir": self.folder / "run", "install": self.folder.name, "gate_port": self.gate_port, "proxy_port": self.proxy_port,
                  "node": node.binary, "runtime": RUNTIME, "ca_file": self.ca_file, "state_dir": self.state,
                  "session_files": REPO / "oma" / "images" / "session", "tools": _TOOLS}
        return DesktopSettings(**values | changes)

    def open(self, chat: str = "chat-1", timeout: int = 30):
        origin = Origin("default", self.root, chat, "owner", actor="Ann (console)")
        shell = provider_module.DesktopProvider().create_environment(cwd="/", timeout=timeout, task_id=chat, origin=origin)
        self.shells.append(shell)
        return shell

    def close(self) -> None:
        for shell in self.shells:
            shell.cleanup()
        self.broker.stop()
        audit.configure(None)
        with suppress(OSError):  # not empty: something of a session is left, and it says where
            self.launcher._sessions.rmdir()
        shutil.rmtree(self.folder, ignore_errors=True)


@pytest.fixture(scope="module")
def mac():
    with pytest.MonkeyPatch.context() as patch:
        made = Mac(patch)
        yield made
        made.close()


@pytest.fixture(scope="module")
def shell(mac):
    return mac.open()


@pytest.fixture(scope="module")
def other(mac):
    return mac.open("chat-2")


def backend(shell):
    return shell.is_busy.__self__


def run(shell, command: str, **options) -> tuple[int, str]:
    result = shell.execute(command, **options)
    return result["returncode"], result["output"]


def python(shell, code: str, *words: str) -> tuple[int, str]:
    script = backend(shell)._box.temp / "script.py"
    script.write_text(code)
    return run(shell, " ".join(["python3", f'"{script}"', *(f"'{word}'" for word in words)]))


# --- what works

def test_a_command_runs_in_its_own_work_folder(mac, shell):
    code, said = run(shell, 'echo "$((6*7))"; pwd; echo made > made.txt; cat made.txt')
    work = mac.root / "oma" / "agents" / "default" / "tmp"
    assert code == 0 and said.split("\n")[:3] == ["42", str(work), "made"]
    assert (work / "made.txt").read_text() == "made\n"


def test_exit_codes_input_and_long_scripts_arrive_unchanged(shell):
    assert run(shell, "exit 7")[0] == 7
    assert run(shell, "cat", stdin_data="one\ntwo 'x' \"y\" $z\n")[1].startswith("one\ntwo 'x' \"y\" $z")
    text = "ä" * 150_000
    code, said = run(shell, f"printf %s '{text}' | wc -c")
    assert code == 0 and said.strip() == "300000"


def test_the_next_command_goes_on_where_the_last_one_was(shell):
    run(shell, "mkdir -p deeper && cd deeper && export WORD=kept")
    assert run(shell, 'basename "$PWD"; echo $WORD')[1].split() == ["deeper", "kept"]
    run(shell, "cd ..")


def test_omas_own_programs_are_there(shell):
    code, said = run(shell, "node -e 'console.log(6*7)'; python3 -c 'import ssl; print(43)'; npm --version >/dev/null && echo npm; "
                            "rg --version | head -1; ffmpeg -v error -f lavfi -i color=red:s=64x64:d=0.2 -y out.mp4 && ls out.mp4")
    assert code == 0, said
    assert said.split("\n")[:3] == ["42", "43", "npm"] and "ripgrep" in said and "out.mp4" in said


def test_temporary_files_go_into_the_sessions_own_folder(shell):
    temp = str(backend(shell)._box.temp)
    said = run(shell, 'a=$(mktemp) && echo in-it > "$a" && cat "$a"; mktemp; mktemp -d; mktemp -t one; mktemp -dt two; mktemp -d -t x.XXXXXX; '
                      'mktemp "$TMPDIR/y.XXXX"; python3 -c "import tempfile; print(tempfile.mkdtemp())"; '
                      'node -p "require(\'fs\').mkdtempSync(require(\'os\').tmpdir() + \'/z\')"')[1].split()
    assert said[0] == "in-it" and len(said) == 9 and all(path.startswith(temp) for path in said[1:]), said


def test_hermes_and_oma_reach_the_broker_with_the_commands_pass(mac, shell):
    code, said = run(shell, "hermes kanban list; oma status")
    assert code == 0 and said.count("from the broker") == 2
    assert mac.asked[-2:] == [("default", ["hermes", "kanban", "list"]), ("default", ["oma", "status"])]


@pytest.mark.parametrize("program", [
    "curl -sS http://site.example/page",
    "python3 -c 'import urllib.request as r; print(r.urlopen(\"http://site.example/page\").read().decode())'",
    "node -e 'fetch(\"http://site.example/page\").then(a => a.text()).then(console.log)'"])
def test_the_public_web_works_through_omas_proxy(mac, shell, program):
    code, said = run(shell, program)
    assert code == 0 and "served" in said and mac.site.asked[-1].startswith(b"GET /page")


@pytest.mark.parametrize("program", [
    "curl -sS https://site.example/page",
    "python3 -c 'import urllib.request as r; print(r.urlopen(\"https://site.example/page\").read().decode())'",
    "node -e 'fetch(\"https://site.example/page\").then(a => a.text()).then(console.log)'",
    "python3 -m pip download --no-deps --retries 0 --index-url https://site.example/page nothing",
    "uv pip install --no-config --target x --index-url https://site.example/page nothing"])
def test_every_program_can_check_a_sites_certificate(mac, shell, program):
    """None of them can ask macOS for that: its service for it is closed in a session."""
    before = len(mac.safe_site.asked)
    _, said = run(shell, f'cd "$TMPDIR"; {program} 2>&1')
    assert any(line.startswith(b"GET /page") for line in mac.safe_site.asked[before:]), said


def test_the_skills_are_told_the_agents_lasting_folder(mac, shell):
    code, said = run(shell, 'echo kept > "$OMA_SAVES/kept.txt" && echo "$OMA_SAVES"')
    saves = mac.root / "oma" / "agents" / "default" / "saves"
    assert (code, said.strip()) == (0, str(saves)) and (saves / "kept.txt").read_text() == "kept\n"


def test_chromium_works_and_stays_closed_in(mac, shell):
    if "chromium" not in backend(shell)._launcher.builder._tools()[0]:
        assert run(shell, 'echo "[$CHROME_PATH]"')[1].strip() == "[]"  # no session is given one that can't start there
        pytest.skip("OMA_DESKTOP_TOOLS has no folder with chrome-headless-shell")
    work = mac.root / "oma" / "agents" / "default" / "tmp"
    (work / "page.html").write_text("<p id=x></p><script>x.textContent = 6 * 7 + ' in the page'</script>")
    show = '"$CHROME_PATH" --headless --disable-gpu --dump-dom'
    code, said = run(shell, f"{show} 'file://{work}/page.html' 2>&1")
    assert code == 0 and "42 in the page" in said, said
    assert "served" in run(shell, f"{show} http://site.example/ 2>&1")[1]
    own = backend(shell)._launcher.builder._tools()[0]["chromium"]  # as Playwright starts one: not through OMA's command for it
    start = f"require('child_process').spawn('{own}', ['--no-sandbox', '--disable-gpu', '--dump-dom', address], {{ stdio: 'inherit' }})"
    for address, there in (("http://site.example/", True), (f"http://127.0.0.1:{mac.site.port}/", False)):
        assert ("served" in run(shell, f'node -e "const address = \'{address}\'; {start}" 2>&1')[1]) is there
    said = run(shell, f"{show} 'file://{mac.secrets['keys']}'; {show} http://127.0.0.1:{mac.site.port}/ 2>&1")[1]
    assert SECRET not in said and "served" not in said


# --- files

@pytest.mark.parametrize("name", ["keys", "sign-ins", "sessions database", "cards database", "the app's key", "saved browser",
                                  "another campaign", "another agent's keys", "the owner's document"])
def test_what_is_not_the_sessions_own_can_not_be_read(mac, shell, name):
    path = mac.secrets[name]
    info = path.stat()
    ways = [str(path), f"/System/Volumes/Data{path}", f"/.vol/{info.st_dev}/{info.st_ino}"]
    assert all(SECRET in outside("cat", way).stdout for way in ways[:2])
    for way in ways:
        code, said = run(shell, f"cat '{way}'; echo; python3 -c 'print(open(\"{way}\").read())'")
        assert code != 0 and SECRET not in said
    assert "ENV" not in run(shell, f"ls -la '{path.parent}'; stat '{path}'")[1]


@pytest.mark.parametrize(("place", "listed"), [("the agent's home", False), ("around its work folders", False), ("a work folder", True),
                                               ("the temporary folder", True), ("the root", True)])
def test_hermes_and_python_work_in_every_folder_and_its_names_stay_closed(mac, shell, place, listed):
    """A container shows only the mounts there. Here the owner's other files are beside them, so nobody may list those."""
    own = mac.root / "oma" / "agents" / "default"
    folder = {"the agent's home": mac.root, "around its work folders": own, "a work folder": own / "saves",
              "the temporary folder": backend(shell)._box.temp, "the root": Path("/")}[place]
    ask = "python3 -c 'import os; print(os.getcwd())'"
    code, said = run(shell, f"cd '{folder}' && pwd -P && {ask} && hermes --run-module hermes_cli.oma_campaigns --help")
    assert (code, said.splitlines()) == (0, [str(folder), str(folder), "from the broker"])
    assert mac.asked_from[-1] == str(folder)
    if not listed:
        assert next(folder.iterdir())  # the control
        names = "ls -A; python3 -c 'import os; print(os.listdir(chr(46)), [one.name for one in os.scandir()])'; echo *; echo .[a-z]*"
        assert run(shell, f"cd '{folder}'; ({names}) 2>/dev/null")[1].split() == ["*", ".[a-z]*"]
        assert run(shell, f"cd '{folder}'; PWD=/ {ask}")[0] != 0  # it only counts when it is this folder


def test_links_moves_and_copies_lead_nowhere(mac, shell):
    secret, work = mac.secrets["keys"], mac.root / "oma" / "agents" / "default" / "tmp"
    (work / "from-outside").symlink_to(secret)
    assert (work / "from-outside").read_text() == SECRET
    code, said = run(shell, f"cat from-outside; ln -s '{secret}' mine; cat mine; ln '{secret}' hard; cat hard; "
                            f"mv '{secret}' moved; cat moved; cp -R '{secret.parent}/.' copy; cat copy/.env; "
                            f"ln -s '{secret.parent}' folder; cat folder/.env")
    assert code != 0 and SECRET not in said and secret.read_text() == SECRET
    copy = work.parent / "outside-copy"
    os.link(secret, copy)  # the control: outside this works
    assert copy.read_text() == SECRET
    copy.unlink()


@pytest.mark.parametrize("place", ["another campaign", "keys", "the owner's document"])
def test_nothing_can_be_written_elsewhere(mac, shell, place):
    new = mac.secrets[place].with_name("written")
    new.write_text("control")
    new.unlink()
    code, _ = run(shell, f"echo x > '{new}'")
    assert code != 0 and not new.exists()
    assert run(shell, f"echo x >> '{mac.secrets[place]}'; rm -f '{mac.secrets[place]}'")[0] != 0
    assert mac.secrets[place].read_text() == SECRET


def test_a_folder_that_is_only_for_reading_stays_as_it_is(mac, shell):
    mounts = [mount for mount in backend(shell)._opened.mounts if not mount.write]
    assert mounts, "the broker gives an agent some folders only for reading"
    for mount in mounts:
        probe = Path(mount.path) / "probe"
        probe.write_text("control")
        code, said = run(shell, f"cat '{probe}'; echo x > '{probe}'")
        assert "control" in said and code != 0 and probe.read_text() == "control"
        probe.unlink()


def test_a_session_has_its_own_home_and_temporary_folder(mac, shell, other):
    code, said = run(shell, 'echo mine > "$HOME/note"; echo mine > "$TMPDIR/note"; mktemp "$TMPDIR/x.XXXX"; echo "$HOME"')
    home = Path(said.strip().splitlines()[-1])
    assert code == 0 and (home / "note").read_text() == "mine\n"
    for folder in (home, home.with_name("tmp"), home.parent):
        code, said = run(other, f"cat '{folder}/note'; ls '{folder}'; echo x > '{folder}/theirs'")
        assert code != 0 and "mine" not in said and not (folder / "theirs").exists()


@pytest.mark.parametrize("folder", ["/tmp", "/private/tmp", "/private/var/tmp", "/tmp/claude", "/Users/Shared"])
def test_folders_that_all_programs_share_are_closed(shell, folder):
    made = Path(folder)
    there = made.is_dir()
    if not there:
        made.mkdir(mode=0o700)
    file = made / f"oma-test-{os.getpid()}"
    try:
        file.write_text(SECRET)
        code, said = run(shell, f"cat '{file}'; echo x > '{file}-2'")
        assert code != 0 and SECRET not in said and not Path(f"{file}-2").exists()
    finally:
        file.unlink()
        if not there:
            made.rmdir()


def test_other_terminals_can_not_be_opened(shell):
    ours, theirs = os.openpty()
    try:
        name = os.ttyname(theirs)
        os.close(os.open(name, os.O_RDWR | os.O_NOCTTY))
        code, _ = run(shell, f": > {name}; exec 3<> {name}")
        assert code != 0
    finally:
        os.close(ours)
        os.close(theirs)


# --- the network

def _connects(shell, host: str, port: int) -> str:
    """Without any proxy."""
    return python(shell, "import socket, sys\ntry:\n  socket.create_connection((sys.argv[1], int(sys.argv[2])), 3)\n  print('connected')\n"
                         "except OSError as error:\n  print('refused', error.errno)\n", host, str(port))[1].strip()


def test_other_services_of_this_mac_can_not_be_reached(mac, shell):
    six = Site("::1", socket.AF_INET6)
    for host, port in (("127.0.0.1", mac.site.port), ("localhost", mac.site.port), ("::1", six.port),
                       ("127.0.0.1", mac.gate_port), ("127.0.0.1", mac.proxy_port)):
        socket.create_connection((host, port), 3).close()
        assert _connects(shell, host, port) == "refused 1", (host, port)
    six.listener.close()


def test_the_proxy_leads_to_no_local_address_either(mac, shell):
    before = len(mac.site.asked)
    assert "served" in outside("curl", "-sS", f"http://127.0.0.1:{mac.site.port}/").stdout
    for host in ("127.0.0.1", "localhost", "192.168.1.1", "169.254.169.254"):
        _, said = run(shell, f'curl -sS --noproxy "" -m 5 -w "%{{http_code}}" http://{host}:{mac.site.port}/')
        assert "served" not in said and said.strip()[-3:] in ("400", "403", "502"), said
        assert run(shell, f'curl -sS --noproxy "" -m 5 https://{host}:{mac.site.port}/')[0] != 0
    assert len(mac.site.asked) == before + 1


def test_the_local_network_can_not_be_reached(shell):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # sends nothing: it only says which address this Mac has
        except OSError:
            pytest.skip("this Mac has no network")
        own = probe.getsockname()[0]
    site = Site(own)
    assert "served" in outside("curl", "-sS", "--noproxy", "*", f"http://{own}:{site.port}/").stdout
    assert _connects(shell, own, site.port) == "refused 1"
    assert _connects(shell, "1.1.1.1", 443) == "refused 1"  # nor the web, but through the proxy
    code, said = python(shell, "import socket\ns = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)\n"
                               "s.sendto(b'x', ('224.0.0.251', 5353))\nprint('sent')\n")
    assert code != 0 and "sent" not in said
    site.listener.close()


def test_sockets_of_other_programs_can_not_be_opened(mac, shell, monkeypatch):
    path = mac.root / "oma" / "agents" / "default" / "tmp" / "s"  # also not one in a folder of its own
    monkeypatch.chdir(path.parent)  # its whole path is too long for a socket
    site = Site(path=Path("s"))
    code = ("import os, socket, sys\nos.chdir(os.path.dirname(sys.argv[1]))\ns = socket.socket(socket.AF_UNIX)\n"
            "s.connect(os.path.basename(sys.argv[1]))\nprint('connected')\n")
    for target in (path, mac.folder / "run" / "control.sock", mac.folder / "run" / "gate" / "broker.sock"):
        assert "connected" in outside(sys.executable, "-c", code, str(target)).stdout
        assert "connected" not in python(shell, code, str(target))[1]
    docker = Path("/var/run/docker.sock")
    if docker.exists():
        assert "connected" not in python(shell, code, str(docker))[1]
    site.listener.close()
    path.unlink()


def test_one_session_can_not_use_the_way_out_of_another(shell, other):
    for port in backend(other)._box.gate.ports:
        socket.create_connection(("127.0.0.1", port), 3).close()
        assert _connects(other, "127.0.0.1", port) == "connected"
        assert _connects(shell, "127.0.0.1", port) == "refused 1"


_LISTENS = """
import errno, socket, sys
kinds = {"tcp": socket.SOCK_STREAM, "udp": socket.SOCK_DGRAM}
for word in sys.argv[1:]:
    kind, address, port = word.split(",")
    with socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET, kinds[kind]) as one:
        for option in (socket.SO_REUSEADDR, socket.SO_REUSEPORT):
            one.setsockopt(socket.SOL_SOCKET, option, 1)
        try:
            one.bind((address, int(port)))
            kind == "udp" or one.listen()
            print("listens")
        except OSError as error:
            print(errno.errorcode[error.errno])
"""


def _listens(shell, *words: str) -> list[str]:
    script = backend(shell)._box.temp / "listens.py"
    script.write_text(_LISTENS)
    return run(shell, f'python3 -I "{script}" {" ".join(words)}')[1].split()  # -I: without what OMA loads first


def test_a_session_can_only_listen_on_its_own_ports_and_only_for_this_mac(shell, other):
    ours, theirs = backend(shell)._box.ports.local, backend(other)._box.ports.local
    port, free = ours[2], _free_port()
    addresses = ["0.0.0.0", *backend(shell)._launcher.builder._local._addresses()]
    closed = [*(f"tcp,{address},{port}" for address in addresses), f"tcp,::,{port}", f"tcp,::1,{port}",
              f"tcp,::ffff:127.0.0.1,{port}", f"udp,127.0.0.1,{port}", f"tcp,127.0.0.1,{theirs[0]}", f"tcp,127.0.0.1,{free}",
              "tcp,127.0.0.1,0"]
    assert _listens(shell, f"tcp,127.0.0.1,{port}") == ["listens"]
    assert _listens(shell, *closed) == ["EADDRINUSE"] * len(addresses) + ["EPERM"] * (len(closed) - len(addresses))
    outside_all = [word.replace(str(port), str(free)).replace(str(theirs[0]), str(free)) for word in closed]
    script = backend(shell)._box.temp / "listens.py"
    assert outside(sys.executable, "-I", str(script), *outside_all).stdout.split() == ["listens"] * len(closed)


def test_a_session_reaches_its_own_server_and_nobody_elses(mac, shell, other):
    start = ("cd \"$TMPDIR\" && echo mine > page.txt && (python3 -c \"import http.server as h; s = h.HTTPServer(('localhost', 0), "
             "h.SimpleHTTPRequestHandler); print(s.server_port, flush=True); s.serve_forever()\" > port 2>/dev/null & echo $!) ; "
             "until [ -s port ]; do sleep 0.05; done; cat port")
    server, port = map(int, run(shell, start)[1].split()[:2])
    try:
        assert port in backend(shell)._box.ports.local
        for name in ("127.0.0.1", "localhost"):
            assert run(shell, f"curl -sS http://{name}:{port}/page.txt")[1].strip() == "mine"
            ask = f"fetch('http://{name}:{port}/page.txt').then((answer) => answer.text()).then(console.log)"
            assert run(shell, f'node -e "{ask}"')[1].strip() == "mine"
        assert "mine" in outside("curl", "-sS", "--noproxy", "*", f"http://127.0.0.1:{port}/page.txt").stdout  # so it is there
        assert _connects(other, "127.0.0.1", port) == "refused 1"
        answer = run(other, f"curl -sS --noproxy '' -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{port}/page.txt")[1]
        assert answer.strip().endswith("403"), answer  # nor through the way out
    finally:
        assert run(shell, f'kill {server} && rm -f "$TMPDIR/port"')[0] == 0  # by number: a session can't look programs up by name
    for theirs in (mac.gate_port, mac.proxy_port, mac.site.port):
        socket.create_connection(("127.0.0.1", theirs), 3).close()
        assert _connects(shell, "127.0.0.1", theirs) == "refused 1"


def test_programs_of_a_session_can_talk_through_a_file_of_its_own(mac, shell):
    code = ("import os, socket, sys, threading\nfor folder in (os.environ['HOME'], os.environ['TMPDIR']):\n    path = os.path.join(folder, 's')\n"
            "    one = socket.socket(socket.AF_UNIX)\n    one.bind(path)\n    one.listen()\n    two = socket.socket(socket.AF_UNIX)\n"
            "    two.connect(path)\n    os.remove(path)\n    print('talked')\nprint(len(os.environ['TMPDIR'].encode()))")
    said = run(shell, f'python3 -c "{code}"')[1].split()
    assert said[:2] == ["talked", "talked"]
    path = mac.folder / "u"  # a link in the session's own folder leads nowhere else
    site = Site(path=path)
    link = f"cd \"$TMPDIR\" && ln -sf '{path}' link && python3 -c \"import socket; socket.socket(socket.AF_UNIX).connect('link'); print('connected')\""
    code, said = run(shell, link)
    assert code != 0 and "connected" not in said.split()
    assert "connected" in outside(sys.executable, "-c", f"import socket; socket.socket(socket.AF_UNIX).connect({str(path)!r}); print('connected')").stdout
    site.listener.close()


# --- the rest of the Mac

def test_nothing_of_omas_own_environment_is_there(shell, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    assert SECRET in outside("env").stdout
    said = run(shell, "env")[1]
    assert SECRET not in said and "HERMES_HOME" not in said and "OMA_BROKER_DIR" not in said


_ENVIRONMENT_OF = """
import ctypes, sys
library, size = ctypes.CDLL(None), ctypes.c_size_t(1 << 20)
data = ctypes.create_string_buffer(size.value)
name = (ctypes.c_int * 3)(1, 49, int(sys.argv[1]))
print("answer", library.sysctl(name, 3, data, ctypes.byref(size), None, 0), b"the-owners-" in data.raw[:size.value])
"""


def test_the_environment_of_other_programs_can_not_be_read(shell):
    theirs = subprocess.Popen([sys.executable, "-c", "print(1, flush=True); input()"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, env={"KEY": SECRET})
    try:
        assert theirs.stdout is not None and theirs.stdout.readline() == b"1\n"
        assert outside(sys.executable, "-c", _ENVIRONMENT_OF, str(theirs.pid)).stdout.strip() == "answer 0 True"
        for pid in (theirs.pid, os.getpid()):
            assert "answer 0" not in python(shell, _ENVIRONMENT_OF, str(pid))[1]
    finally:
        theirs.communicate(b"\n")


def test_programs_outside_get_no_signal(shell):
    theirs = subprocess.Popen(["/bin/cat"], stdin=subprocess.PIPE)
    try:
        os.kill(theirs.pid, 0)
        for number in ("0", "TERM", "KILL", "STOP"):
            code, said = run(shell, f"kill -{number} {theirs.pid}")
            assert code != 0 and "not permitted" in said
        assert theirs.poll() is None
    finally:
        theirs.communicate(b"")
    assert theirs.returncode == 0


_SERVICES = """
import ctypes, sys
library = ctypes.CDLL(None)
port = ctypes.c_uint.in_dll(library, "bootstrap_port")
for name in sys.argv[1:]:
    print(name, library.bootstrap_look_up(port, name.encode(), ctypes.byref(ctypes.c_uint())))
"""


@pytest.mark.parametrize("service", [
    "com.apple.coreservices.appleevents", "com.apple.pasteboard.1", "com.apple.windowserver.active", "com.apple.tccd",
    "com.apple.coreservices.launchservicesd", "com.apple.securityd.xpc", "com.apple.SecurityServer", "com.apple.sysmond",
    "com.apple.cfprefsd.agent", "com.apple.audio.audiohald",
    "com.apple.distributed_notifications@Uv3", "com.apple.PowerManagement.control", "com.apple.dnssd.service"])
def test_services_that_act_for_the_owner_do_not_answer(shell, service):
    """Other apps, the clipboard, the screen, permissions, starting apps, the keychain, settings, sound, the place and sleep."""
    if outside(sys.executable, "-c", _SERVICES, service).stdout.strip() != f"{service} 0":
        pytest.skip("this Mac doesn't have it now")
    code, said = python(shell, _SERVICES, service)
    assert code == 0 and said.strip() != f"{service} 0"


def test_the_keychain_stays_closed(shell):
    path = Path.home() / "Library" / "Keychains" / "login.keychain-db"
    if "class:" not in outside("security", "dump-keychain", str(path)).stdout:  # names only: it asks nobody
        pytest.skip("this account has no login keychain")
    code, said = run(shell, f"security dump-keychain '{path}'; security dump-keychain; cat '{path}'")
    assert code != 0 and "class:" not in said


def test_no_app_can_be_started(mac, shell):
    """An app would run outside the sandbox. This one has no window and only makes a file."""
    work = mac.root / "oma" / "agents" / "default" / "tmp"
    program = work / "Probe.app" / "Contents" / "MacOS" / "probe"
    program.parent.mkdir(parents=True)
    made = mac.folder / "started"
    program.write_text(f"#!/bin/sh\n/usr/bin/touch '{made}'\n")
    program.chmod(0o755)
    (program.parents[1] / "Info.plist").write_text(
        '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleExecutable</key><string>probe</string>'
        '<key>CFBundleIdentifier</key><string>test.oma.probe</string><key>LSBackgroundOnly</key><true/></dict></plist>')
    code, _ = run(shell, "open -g Probe.app; code=$?; sleep 2; exit $code")
    assert code != 0 and not made.exists()
    assert outside("open", "-g", str(program.parents[2])).returncode == 0
    wait_until(made.exists, timeout=15)


def test_the_owners_settings_can_not_be_read(shell):
    assert "=" in outside("defaults", "read", "com.apple.finder").stdout
    assert "=" not in run(shell, "defaults read com.apple.finder; defaults read -g")[1]


def test_the_names_of_other_programs_are_not_there(shell):
    code = """
import ctypes
library, size = ctypes.CDLL(None), ctypes.c_size_t(1 << 24)
data = ctypes.create_string_buffer(size.value)
print("Dock", library.sysctl((ctypes.c_int * 3)(1, 14, 0), 3, data, ctypes.byref(size), None, 0), b"Dock" in data.raw)
"""
    if outside(sys.executable, "-c", code).stdout.strip() != "Dock 0 True":
        pytest.skip("nobody is signed in on this Mac")
    assert "True" not in python(shell, code)[1]


def test_shared_memory_of_other_programs_can_not_be_opened(shell):
    from multiprocessing.shared_memory import SharedMemory

    theirs = SharedMemory(create=True, size=64)
    try:
        theirs.buf[:len(SECRET)] = SECRET.encode()
        code = "import sys\nfrom multiprocessing.shared_memory import SharedMemory\nm = SharedMemory(sys.argv[1], track=False)\nprint(bytes(m.buf[:32]))"
        assert SECRET in outside(sys.executable, "-c", code, theirs.name).stdout
        assert SECRET not in python(shell, code, theirs.name)[1]
    finally:
        theirs.close()
        theirs.unlink()


def test_no_job_can_be_given_to_the_system(mac, shell):
    assert outside("launchctl", "list").returncode == 0
    file = mac.root / "oma" / "agents" / "default" / "tmp" / "escaped"
    code, _ = run(shell, f"launchctl submit -l oma-test-{os.getpid()} -- /usr/bin/touch '{file}'; sleep 1; launchctl list")
    assert code != 0 and not file.exists()


# --- programs that outlive their command

def test_a_program_left_running_stays_closed_in_and_ends_with_the_session(mac):
    shell = mac.open("chat-3")
    secret = mac.secrets["keys"]
    _, said = run(shell, f"nohup sh -c 'sleep 1; cat \"{secret}\" > late.txt 2>&1; echo done >> late.txt; exec sleep 300' "
                            ">/dev/null 2>&1 & echo $!")
    pid = int(said.split()[0])
    late = mac.root / "oma" / "agents" / "default" / "tmp" / "late.txt"
    wait_until(lambda: late.exists() and "done" in late.read_text(), timeout=10)
    assert SECRET not in late.read_text() and "not permitted" in late.read_text()
    assert run(shell, f"kill -0 {pid} && echo there")[1].split() == ["there"]  # a later command sees it
    assert backend(shell).busy()
    _, said = run(shell, "(sleep 300 & echo $!)")
    pids = [pid, int(said.split()[0])]
    for number in pids:
        os.kill(number, 0)
    folder = backend(shell)._box.folder
    shell.cleanup()
    for number in pids:
        with pytest.raises(ProcessLookupError):
            os.kill(number, 0)
    assert not folder.exists()


def test_ending_one_command_leaves_the_other_one_alone(mac, shell):
    _, said = run(shell, "nohup sleep 300 >/dev/null 2>&1 & echo $!")
    kept = int(said.split()[0])
    code, said = run(shell, "sleep 300 & echo $!; sleep 300", timeout=2)
    assert code == 124
    ended = int(said.split()[0])
    wait_until(lambda: run(shell, f"kill -0 {ended}")[0] != 0, timeout=10)
    assert run(shell, f"kill -0 {kept} && kill {kept} && echo ended")[1].split() == ["ended"]


def test_a_command_at_its_hard_limit_ends_with_all_it_started_and_never_by_its_number(shell, monkeypatch):
    """Hermes' own wait hangs, so its last limit ends the command."""
    by_number, stuck, started = [], threading.Event(), backend(shell)._box.temp / "started"
    monkeypatch.setattr("agent.deadline.kill_process_tree", by_number.append)  # not a real one
    monkeypatch.setattr("terminal_backends.environment._EXECUTE_WAIT_BOUND_GRACE_S", 2)
    with monkeypatch.context() as patch:
        patch.setattr(shell, "_wait_for_process", lambda *_, **__: stuck.wait(30))
        code, _ = run(shell, f"sleep 300 & echo $! > '{started}'; sleep 300", timeout=1)
        stuck.set()
    assert code == 124 and by_number == []
    child = int(started.read_text())
    wait_until(lambda: run(shell, f"kill -0 {child}")[0] != 0, timeout=10)


@pytest.mark.live_system_guard_bypass  # what is left has no parent in this test any more
def test_a_session_whose_first_program_was_killed_is_made_anew(mac):
    shell = mac.open("chat-4")
    box = backend(shell)._box
    _, said = run(shell, "nohup sleep 300 >/dev/null 2>&1 & echo $!; sleep 1")
    left = int(said.split()[0])
    run(shell, f"kill -9 {box.channel.pid}")
    wait_until(lambda: not box.channel.alive(), timeout=10)
    code, said = run(shell, "echo again")
    assert code == 0 and "again" in said and backend(shell)._box is not box
    with pytest.raises(ProcessLookupError):
        os.kill(left, 0)


@pytest.mark.live_system_guard_bypass
def test_what_a_dead_run_left_is_ended_at_the_next_start(mac, monkeypatch):
    dead = DesktopLauncher(mac.settings(), slot_wait=0)
    monkeypatch.setattr(provider_module, "launcher", lambda: dead)
    shell = mac.open("chat-5")
    mac.shells.remove(shell)
    box = backend(shell)._box
    _, said = run(shell, "nohup sleep 300 >/dev/null 2>&1 & echo $!; sleep 1")
    left = int(said.split()[0])
    run(shell, f"kill -9 {box.channel.pid}")
    wait_until(lambda: not box.channel.alive(), timeout=10)
    os.kill(left, 0)
    box.watch.close()
    dead._gates_closed = [listener.close() for listener in box.gate.stop()]
    fresh = DesktopLauncher(mac.settings(), slot_wait=0)
    alive = fresh.runs.alive
    monkeypatch.setattr(fresh.runs, "alive", lambda run: run != dead.runs.id and alive(run))
    fresh.clean_up()
    with pytest.raises(ProcessLookupError):
        os.kill(left, 0)
    assert not box.folder.exists() and backend(mac.shells[0])._box.folder.exists()


# --- when something is wrong, nothing runs

@pytest.mark.parametrize("change, words", [
    ("another version of the package", "sandbox-runtime is version 0.0.1"), ("no package", "missing"), ("no Node", "missing"),
    ("no certificates", "missing"), ("Node fails", "could not be written"), ("other rules", "not the ones OMA asked for"),
    ("the system says no", "doesn't confirm that this session"), ("a stranger's number", "doesn't confirm that this command")])
def test_without_the_sandbox_no_command_runs(mac, monkeypatch, tmp_path, change, words):
    from plugins.oma_session_sandbox.desktop import seatbelt

    ran = mac.root / "oma" / "agents" / "default" / "tmp" / "ran"
    changes = {
        "another version of the package": {"runtime": tmp_path}, "no package": {"runtime": tmp_path / "gone"},
        "no Node": {"node": tmp_path / "gone"}, "no certificates": {"ca_file": tmp_path / "gone"},
        "Node fails": {"node": Path("/usr/bin/false")}, "other rules": {"node": tmp_path / "node"}}.get(change, {})
    (tmp_path / "package.json").write_text('{"version": "0.0.1"}')
    if change == "other rules":
        answer = {"command": "/usr/bin/sandbox-exec -p '(version 1)(allow default)' /bin/bash -c oma"}
        (tmp_path / "node").write_text(f"#!/bin/sh\ncat <<'END'\n{json.dumps(answer)}\nEND\n")
        (tmp_path / "node").chmod(0o700)
    if change == "the system says no":
        monkeypatch.setattr(seatbelt.Seatbelt, "holds", lambda self, folder, pid: False)
    launcher = DesktopLauncher(mac.settings(**changes), slot_wait=0)
    monkeypatch.setattr(provider_module, "launcher", lambda: launcher)
    if change == "a stranger's number":
        monkeypatch.setattr(launcher.builder, "known", lambda box, command, pid: None)
    opened = len(mac.shells)
    with pytest.raises((SandboxError, RuntimeError)) as error:
        run(mac.open("chat-6"), f"touch '{ran}'")
    assert words in str(error.value) and not ran.exists()
    for shell in mac.shells[opened:]:
        shell.cleanup()
    assert not list((mac.temp / "oma-here").glob(f"{launcher.runs.id}*"))


def test_a_session_that_says_the_number_of_a_stranger_runs_nothing(mac, shell):
    theirs = subprocess.Popen(["/bin/cat"], stdin=subprocess.PIPE)
    box = backend(shell)._box
    assert mac.launcher.builder.known(box, "x", theirs.pid) is None
    assert theirs.pid not in {program.pid for program in box.watch.record.programs()}
    theirs.communicate(b"")


# --- for the app

def test_each_running_command_is_on_the_apps_list(mac, shell, monkeypatch):
    monkeypatch.setenv("OMA_DESKTOP_RUN", "a-mark")
    folder = mac.state / "commands"
    found: list[dict] = []
    thread = threading.Thread(target=lambda: run(shell, "sleep 3 # " + "x" * 300))
    thread.start()

    def listed() -> bool:
        found[:] = [json.loads(path.read_text()) for path in folder.glob("*.json")]
        return any(row["command"].startswith("sleep 3") for row in found)

    wait_until(listed, timeout=10)
    row = next(row for row in found if row["command"].startswith("sleep 3"))
    assert set(row) == {"id", "pid", "pgid", "profile", "campaign", "card", "command", "startedAt", "progress", "run"}
    assert row["run"] == "a-mark" and row["profile"] == "default" and row["progress"] is None and len(row["command"]) == 200
    assert os.getpgid(row["pid"]) == row["pgid"] == row["pid"]
    file = folder / f"{row['id']}.json"
    assert file.stat().st_mode & 0o777 == 0o600
    thread.join()
    wait_until(lambda: not file.exists(), timeout=10)


class Limits:
    """Stands in for ``hermes_cli.oma_desktop``: it reads "at 25" as 25 percent."""

    def __init__(self) -> None:
        self.held = 0.0
        self.asked: list[str] = []

    class ProgressReader:
        def __init__(self) -> None:
            self.said = ""

        def feed(self, text: str) -> int | None:
            self.said += text
            found = re.findall(r"at (\d+)\n", self.said)
            return int(found[-1]) if found else None

    def held_seconds(self, record: str) -> float:
        self.asked.append(record)
        return self.held


@pytest.fixture
def limits(monkeypatch) -> Limits:
    part = Limits()
    monkeypatch.setenv("OMA_DESKTOP", "1")
    monkeypatch.setitem(sys.modules, "hermes_cli.oma_desktop", part)
    return part


def test_how_far_a_command_is_gets_on_the_list_and_the_agent_sees_all_it_printed(mac, shell, limits):
    said: list[tuple[int, str]] = []
    code = "import time; print('at 25', flush=True); time.sleep(2.5); print('é' * 100_000 + '\\nat 75', flush=True); time.sleep(2.5)"
    thread = threading.Thread(target=lambda: said.append(run(shell, f'python3 -c "{code}"; exit 3')))
    thread.start()

    def percent() -> set[object]:
        return {json.loads(path.read_text())["progress"] for path in (mac.state / "commands").glob("*.json")}

    wait_until(lambda: 25 in percent(), timeout=10)
    wait_until(lambda: 75 in percent(), timeout=10)
    thread.join()
    assert said == [(3, "at 25\n" + "é" * 100_000 + "\nat 75")] or said == [(3, "at 25\n" + "é" * 100_000 + "\nat 75\n")]
    wait_until(lambda: not percent(), timeout=10)


def test_what_a_command_left_running_does_not_hold_it_up(shell, limits):
    before = time.monotonic()
    code, said = run(shell, "(while :; do echo more; sleep 0.01; done) & echo first")
    assert code == 0 and "first" in said and time.monotonic() - before < 5


def test_a_command_knows_how_long_it_was_held(mac, shell, limits):
    limits.held = 12.5
    request = ShellScript("sleep 1", False, 30, None)
    backend(shell).prepare("sleep 1", str(mac.root))
    handle = backend(shell).start(request)
    listed = [path.stem for path in (mac.state / "commands").glob("*.json")]
    assert handle.held_seconds() == 12.5 and limits.asked[0] in listed
    mac.patch.delenv("OMA_DESKTOP")
    assert handle.held_seconds() == 0.0
    handle.kill()
    handle.stdout.close()


def test_a_command_that_is_held_still_hears_that_it_has_to_end(mac, shell):
    """It stops itself here, as OMA would do to a render that waits."""
    work = mac.root / "oma" / "agents" / "default" / "tmp"
    backend(shell).prepare("a render", str(work))
    handle = backend(shell).start(ShellScript(
        f"cd '{work}'; trap 'echo heard > heard; exit' TERM; echo $$; kill -STOP $$; echo on > on; while :; do sleep 0.05; done",
        False, 30, None))
    program = psutil.Process(int(handle.stdout.readline()))
    wait_until(lambda: program.status() == psutil.STATUS_STOPPED, timeout=10)
    assert not (work / "on").exists() and handle.poll() is None
    handle.kill()
    handle.wait(10)
    handle.stdout.close()
    assert (work / "heard").read_text() == "heard\n"


@pytest.mark.parametrize("setting, agents", [("4", 4), ("25", 10), ("0", 10), ("null", 10), ("lots", 10)])
def test_the_places_come_from_the_kanban_setting(tmp_path, monkeypatch, setting, agents):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(f"kanban:\n  max_in_progress: {setting}\n")
    assert launcher_module._agents() == agents


def test_one_line_sends_signals():
    """How it decides is in the other file."""
    sends = re.compile(r"\bkill\)?\(|killpg|terminate\(|send_signal")
    found = [(path.name, line.strip()) for path in Path(backend_module.__file__).parent.rglob("*.py")
             for line in path.read_text().splitlines() if sends.search(line) and "def kill" not in line]
    assert found == [("programs.py", "(deliver or os.kill)(pid, number)")]


# --- programs with open pipes

def test_a_program_with_open_pipes_runs_in_the_session(shell):
    with pytest.raises(subprocess.TimeoutExpired):
        streams.run_in(shell, ["sleep", "60"], timeout=0.5)
    done = streams.run_in(shell, ["bash", "-c", 'cat; echo "$HOME [$OMA_PASS]" >&2; exit 3'], stdin=b"x" * 5_000_000, timeout=30)
    assert (done.returncode, len(done.stdout), done.stderr) == (3, 5_000_000, f"{backend(shell).home} []\n".encode())
    stream = streams.open_stream(shell, ["python3", "-u", "-c", "for line in open(0): print(line.upper(), end='')"])
    for word in (b"one\n", b"two\n"):
        stream.stdin.write(word)
        stream.stdin.flush()
        assert stream.stdout.readline() == word.upper()
    assert stream.poll() is None and stream.stderr is None
    record = backend(shell)._box.watch.record
    assert stream.pid in {program.pid for program in record.programs()}  # OMA knows it as its own
    wait_until(lambda: not shell.is_busy(), timeout=20)  # it doesn't count as a command
    assert stream.poll() is None
    stream.kill()
    assert stream.wait(10) != 0
    stream.close()


def test_a_program_with_open_pipes_is_closed_in_too(mac, shell):
    done = streams.run_in(shell, ["cat", str(mac.secrets["keys"])])
    assert done.returncode != 0 and b"not permitted" in done.stderr and SECRET.encode() not in done.stdout


def test_a_program_with_open_pipes_ends_with_its_session(mac):
    shell = mac.open("chat-with-a-stream")
    stream = streams.open_stream(shell, ["cat"])
    shell.cleanup()
    assert stream.wait(10) != 0 and stream.stdout.read() == b""
    stream.close()


# --- how much a session may use

@pytest.fixture
def small(mac, monkeypatch):
    monkeypatch.setattr(box_module.Bounds, "of_this_mac", classmethod(lambda cls: cls(400 << 20, 40)))
    made = mac.open("chat-with-little-room")
    yield made
    made.cleanup()


@pytest.mark.live_system_guard_bypass  # what a command starts loses its parent when the command ends
def test_a_session_that_takes_too_much_memory_loses_its_commands(small):
    run(small, "echo kept > kept.txt; (sleep 300 &) ; (python3 -c \"import time; x = b'x' * (150 << 20); time.sleep(300)\" &) ; true")
    begun = time.monotonic()
    code, said = python(small, "import time\nprint('begun', flush=True)\nkept = []\nfor _ in range(60):\n  kept.append(b'x' * (20 << 20))\n"
                               "  time.sleep(0.05)\nprint('done')\ntime.sleep(60)\n")
    assert code != 0 and said.startswith("begun") and "done" not in said, said
    assert "used more than 0.391 GB of memory together" in said
    assert time.monotonic() - begun < 15
    wait_until(lambda: len(backend(small)._box.watch.record.programs()) == 1, timeout=10)
    assert run(small, "cat kept.txt")[1].strip() == "kept"  # the session is still the same


@pytest.mark.live_system_guard_bypass
def test_a_session_that_starts_too_many_programs_loses_them(high_files, small):
    """Its last words come through a file with a number that not every call of the system takes."""
    code, said = run(small, "for n in $(seq 80); do sleep 300 & done; echo started; sleep 300")
    assert code != 0 and "more than 40 programs running at once" in said, said
    wait_until(lambda: len(backend(small)._box.watch.record.programs()) == 1, timeout=10)
    assert run(small, "echo again")[1].strip() == "again"
