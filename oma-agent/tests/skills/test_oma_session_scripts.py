"""The scripts that skills ship, inside a session container: no DNS, one web proxy, read-only skills, a home that ends.

``gate`` stands in for the session's web proxy with the answers the real one gives (``hermes_cli/oma_broker/webproxy.py``),
and sends every allowed host to one small website on this computer. A name lookup by the script itself fails the test.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

SKILLS = Path(__file__).parents[2] / "oma-bundle/skills"
SEO = SKILLS / "seo/seo/scripts"
HELPERS = [SKILLS / folder / "oma_session.py" for folder in
           ("functions/site-health/scripts", "seo/seo/scripts", "oma/oma-creatives/scripts", "functions/product-video/scripts")]
REFUSED = {"intranet.test": "403 Address refused", "gone.test": "502 Host not found", "down.test": "502 Host not reachable",
           "busy.test": "503 Too many connections", "unknown.test": "407 Unknown session"}

pytestmark = pytest.mark.platforms("posix")


class _Site(BaseHTTPRequestHandler):
    pages: dict[str, bytes] = {}

    def do_GET(self) -> None:
        body = self.pages.get(self.path)
        self.send_response(404 if body is None else 200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_: object) -> None:
        pass


class _Gate(BaseHTTPRequestHandler):
    site = 0
    asked: list[str] = []

    def _refused(self, host: str) -> bool:
        self.asked.append(host)
        answer = REFUSED.get(host)
        if answer:
            self.wfile.write(f"HTTP/1.1 {answer}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
            self.close_connection = True
        return bool(answer)

    def do_CONNECT(self) -> None:
        if self._refused(self.path.rpartition(":")[0]):
            return
        far = socket.create_connection(("127.0.0.1", self.site))
        self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        back = threading.Thread(target=_copy, args=(far, self.connection), daemon=True)
        back.start()
        _copy(self.connection, far)
        back.join(5)
        self.close_connection = True

    def do_GET(self) -> None:
        host, _, path = self.path.removeprefix("http://").partition("/")
        if self._refused(host.partition(":")[0]):
            return
        body = _Site.pages.get("/" + path, b"")
        self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        self.close_connection = True

    def log_message(self, *_: object) -> None:
        pass


def _copy(source: socket.socket, target: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            target.sendall(data)
        target.shutdown(socket.SHUT_WR)
    except OSError:
        pass


def _load(path: Path, name: str, monkeypatch):
    monkeypatch.syspath_prepend(str(path.parent))
    for other in ("oma_session", "url_safety", name):
        monkeypatch.delitem(sys.modules, other, raising=False)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def _session(monkeypatch, port: int) -> None:
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{port}")
        monkeypatch.setenv(name.lower(), f"http://127.0.0.1:{port}")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "oma-gate,localhost,127.0.0.1,::1")


@pytest.fixture
def gate(monkeypatch):
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), handler) for handler in (_Site, _Gate)]
    for server in servers:
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    _Gate.site, _Gate.asked = servers[0].server_port, []
    _Site.pages = {"/": b"<title>Shop</title><h1>Shop</h1>", "/robots.txt": b"User-agent: *\nAllow: /\n"}
    _session(monkeypatch, servers[1].server_port)

    def no_dns(host, *args, **kwargs):
        if host != "127.0.0.1":
            raise AssertionError(f"looked up {host} itself")
        return lookup(host, *args, **kwargs)

    lookup = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    yield servers[1]
    for server in servers:
        server.shutdown()
        server.server_close()


def test_every_skill_ships_the_same_helper():
    assert len({path.read_bytes() for path in HELPERS}) == 1


# --- the helper


def test_the_tunnel_tells_a_site_that_is_down_from_a_session_without_web(gate, monkeypatch):
    helper = _load(HELPERS[0], "oma_session", monkeypatch)
    with helper.tunnel("shop.test", 80) as link:
        link.sendall(b"GET / HTTP/1.0\r\nHost: shop.test\r\n\r\n")
        assert link.recv(12) == b"HTTP/1.0 200"
    for host, kind in (("intranet.test", helper.Refused), ("gone.test", helper.NoHost), ("busy.test", helper.NoWeb), ("unknown.test", helper.NoWeb)):
        with pytest.raises(kind):
            helper.tunnel(host, 443)
    with pytest.raises(OSError) as down:
        helper.tunnel("down.test", 443)
    assert not isinstance(down.value, (helper.NoWeb, helper.Refused, helper.NoHost))
    _session(monkeypatch, 9)
    with pytest.raises(helper.NoWeb):
        helper.tunnel("shop.test", 443)


def test_a_proxy_that_the_owner_of_a_computer_set_is_not_a_sessions(monkeypatch):
    helper = _load(HELPERS[0], "oma_session", monkeypatch)
    _session(monkeypatch, 3128)
    assert helper.proxy() == ("127.0.0.1", 3128)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "localhost")
    assert helper.proxy() is None and helper.saves() is None
    assert helper.packages({"no_such_module_here": "no-such-package"}) is False  # and nothing was installed


def test_saves_is_the_one_saves_folder_that_can_be_written(monkeypatch, tmp_path, request):
    helper = _load(HELPERS[0], "oma_session", monkeypatch)
    _session(monkeypatch, 3128)
    mounts = tmp_path / "mounts"
    mounts.write_text("overlay / overlay rw 0 0\n"
                      "disk /srv/oma/agents/shop__writer/saves ext4 ro,relatime 0 0\n"
                      "disk /srv/oma/agents/shop__lead/tmp ext4 rw 0 0\n"
                      "disk /srv/my\\040oma/oma/agents/shop__lead/saves ext4 rw,relatime 0 0\n", encoding="utf-8")
    listed = Path("/srv/my oma/oma/agents/shop__lead/saves")
    assert helper.saves(mounts) == listed
    named, missing = tmp_path / "OMA data" / "saves", tmp_path / "missing"  # a Mac has no list, so OMA names the folder
    named.mkdir(parents=True)
    monkeypatch.setenv("OMA_SAVES", str(named))
    assert helper.saves(mounts) == listed and helper.saves(missing) == named
    with monkeypatch.context() as closed:
        closed.setattr(helper.os, "access", lambda path, mode: False)
        assert helper.saves(missing) is None  # it can't be written to
    monkeypatch.chdir(tmp_path)
    shut = tmp_path / "shut"
    (shut / "saves").mkdir(parents=True)
    shut.chmod(0)
    request.addfinalizer(lambda: shut.chmod(0o700))
    for wrong in ("", "OMA data/saves", str(tmp_path / "gone"), *([str(shut / "saves")] if os.geteuid() else [])):  # root enters any folder
        monkeypatch.setenv("OMA_SAVES", wrong)
        assert helper.saves(missing) is None
    monkeypatch.setenv("OMA_SAVES", str(named))
    mounts.write_text("overlay / overlay rw 0 0\n", encoding="utf-8")
    assert helper.saves(mounts) is None  # a server's list without the folder: the name doesn't count there
    monkeypatch.setenv("NO_PROXY", "localhost")
    assert helper.saves(missing) is None  # only in a session


# --- site health


SITE = {"main": "shop.test", "hosts": [], "key_pages": [{"url": "http://shop.test/"}]}


def test_site_health_reads_through_the_web_proxy_and_refuses_private_addresses(gate, monkeypatch):
    health = _load(SKILLS / "functions/site-health/scripts/site_health.py", "site_health", monkeypatch)
    monkeypatch.setattr(health.time, "sleep", lambda seconds: None)
    web = health.Fetcher(workers=2, delay=0)
    assert web.get("http://shop.test/").status == 200
    refused, gone, down = (web.get(f"http://{host}.test/") for host in ("intranet", "gone", "down"))
    assert (refused.status, refused.error) == (0, "not a public address")
    assert (gone.status, gone.error) == (0, "no such host")
    assert down.status == 0 and "not reachable" in down.error
    assert [health.public(f"{host}.test") for host in ("shop", "intranet", "gone", "down")] == [True, False, None, True]


@pytest.mark.parametrize("command", ["discover", "crawl"])
def test_site_health_saves_nothing_when_the_session_has_no_web(gate, monkeypatch, tmp_path, command):
    health = _load(SKILLS / "functions/site-health/scripts/site_health.py", "site_health", monkeypatch)
    monkeypatch.setattr(health.time, "sleep", lambda seconds: None)
    _session(monkeypatch, 9)
    site, out = tmp_path / "SITE.json", tmp_path / "out.json"
    site.write_text(json.dumps(SITE), encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        health.main([command, str(site), "--out", str(out), *(["--mode", "watch"] if command == "crawl" else [])])
    assert "can't reach the web" in str(stopped.value) and not out.exists()


# --- SEO tools


@pytest.fixture
def safety(gate, monkeypatch):
    return _load(SEO / "url_safety.py", "url_safety", monkeypatch)


def test_seo_tools_read_a_page_through_the_web_proxy(safety):
    answer = safety.safe_requests_get("http://shop.test/")
    assert answer.status_code == 200 and "Shop" in answer.text
    assert safety.validate_url_strict("https://shop.test/")[1] == safety.BY_SESSION_PROXY


@pytest.mark.parametrize("url, says", [("http://intranet.test/", "not a public web address"), ("http://gone.test/", "DNS resolution failed"),
                                       ("http://busy.test/", "can't reach the web"), ("http://10.0.0.1/", ""), ("http://169.254.169.254/", ""),
                                       ("http://localhost/", "")])
def test_seo_tools_refuse_what_the_web_proxy_refuses_and_every_private_address(safety, url, says):
    with pytest.raises(safety.URLSafetyError) as refused:
        safety.safe_requests_get(url)
    assert says in str(refused.value)
    assert not {"10.0.0.1", "169.254.169.254", "localhost"} & set(_Gate.asked)


def test_a_checked_host_is_never_dialled_past_the_web_proxy(safety):
    with safety._pin_dns("shop.test", safety.BY_SESSION_PROXY, 443, exempt_hosts=frozenset()), pytest.raises(socket.gaierror):
        socket.getaddrinfo("shop.test", 443)


def test_with_any_other_proxy_seo_tools_check_the_address_themselves(safety, monkeypatch):
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "localhost")
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port or 0))])
    with pytest.raises(safety.URLSafetyError):
        safety.validate_url_strict("https://shop.test/")
    assert _Gate.asked == []


def test_seo_tools_keep_their_files_in_saves_and_a_hermes_home_still_wins(gate, monkeypatch, tmp_path):
    names = ("SEO_HOME", "SEO_DATA_DIR", "SEO_PROFILE_DIR", "SEO_CONFIG_DIR")
    for name in (*names, "HERMES_HOME"):
        monkeypatch.delenv(name, raising=False)
    runtime = _load(SEO / "runtime.py", "runtime", monkeypatch)
    monkeypatch.setattr(runtime.oma_session, "saves", lambda: tmp_path / "saves")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    runtime._use_session_folders()
    assert not any(name in os.environ for name in names)
    monkeypatch.delenv("HERMES_HOME")
    for name in names:  # monkeypatch puts them back after the test
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    runtime._use_session_folders()
    assert {os.environ[name] for name in names} == {str(tmp_path / "saves/seo" / part) for part in ("runtime", "credentials", "dataforseo")} | {str(tmp_path / "saves/seo")}


def test_no_answer_at_all_is_not_a_site_without_a_sitemap(gate, monkeypatch):
    monkeypatch.setitem(sys.modules, "lxml", SimpleNamespace(etree=None))  # it parses sitemaps, and here there is none
    sitemaps = _load(SEO / "sitemap_discovery.py", "sitemap_discovery", monkeypatch)
    assert sitemaps.discover_sitemaps("http://shop.test")["error"] is None
    assert "says nothing about its sitemaps" in sitemaps.discover_sitemaps("http://down.test")["error"]


# --- the creative collector


def test_the_collector_needs_no_hermes_in_a_session(gate, monkeypatch):
    browser = _load(SKILLS / "oma/oma-creatives/scripts/oma_collect/browser.py", "collector_browser", monkeypatch)
    monkeypatch.syspath_prepend(str(SKILLS / "oma/oma-creatives/scripts"))
    monkeypatch.setitem(sys.modules, "tools.browser_url_policy", None)
    monkeypatch.setitem(sys.modules, "utils.url_safety", None)
    browser.check_public("https://shop.test/")
    for url in ("https://intranet.test/", "https://gone.test/", "ftp://shop.test/", "https://user:pass@shop.test/"):
        with pytest.raises(browser.Refused):
            browser.check_public(url)
    with pytest.raises(browser.Unavailable):
        browser.check_public("https://busy.test/")


def test_a_collector_that_was_killed_does_not_keep_the_next_one_waiting(monkeypatch, tmp_path):
    pytest.importorskip("ruamel.yaml")
    scripts = SKILLS / "oma/oma-creatives/scripts"
    monkeypatch.syspath_prepend(str(scripts))
    store = _load(scripts / "oma_collect/store.py", "collector_store", monkeypatch)
    monkeypatch.setattr(store.oma_session, "saves", lambda: tmp_path)
    hold = (f"import sys, time; sys.path.insert(0, {str(scripts)!r}); import oma_session; from pathlib import Path\n"
            f"oma_session.saves = lambda: Path({str(tmp_path)!r})\nfrom oma_collect import store\n"
            "with store.source_lock(None, 'youtube'):\n    print('held', flush=True); time.sleep(60)")
    with subprocess.Popen([sys.executable, "-c", hold], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True) as other:
        assert other.stdout.readline() == "held\n"
        with pytest.raises(TimeoutError), store.source_lock(None, "youtube", wait_seconds=-1):
            pass
        other.kill()
        other.wait()
        with store.source_lock(None, "youtube", wait_seconds=-1):
            pass


# --- the DNS records of a competitor


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_teardown_reads_dns_records_over_https_and_says_when_it_could_not(monkeypatch):
    script = SKILLS / "marketingskills/reverse-engineer-marketing/scripts/teardown.mjs"

    def records(fetch: str) -> dict:
        done = subprocess.run([shutil.which("node"), "--import", "data:text/javascript," + fetch, str(script), "dns", "shop.test"],
                              env={**os.environ, "NO_PROXY": "oma-gate,localhost"}, capture_output=True, text=True, timeout=60, check=False)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    found = records("globalThis.fetch=async u=>{const q=new URL(u).searchParams;const a={TXT:[{type:16,data:'%22v=spf1 include:_spf.google.com%22'}],"
                    "MX:[{type:15,data:'1 aspmx.l.google.com.'}]}[q.get('type')];return{ok:true,json:async()=>({Answer:q.get('name')==='shop.test'?a:[]})}}")
    assert found["mail"] == ["Google Workspace"] and "incomplete" not in found
    lost = records("globalThis.fetch=async()=>{throw new Error('no web')}")
    assert lost["mail"] == [] and lost["unread"] and "proves nothing" in lost["incomplete"]


# --- the kits


@pytest.fixture
def kit(tmp_path, monkeypatch):
    """``setup.sh`` with stand-in tools: ``uv venv`` makes a Python that runs, and ``uv.log`` counts them."""
    tools = tmp_path / "tools"
    tools.mkdir()
    fake = {
        "uv": f'echo "$1 ${{UV_PYTHON_INSTALL_DIR:-default}}" >> "{tmp_path}/uv.log"\n[ "$1" = venv ] || exit 0\nfor to; do :; done\n'
              'mkdir -p "$to/bin"; printf "#!/bin/sh\\nexit 0\\n" > "$to/bin/python"; chmod +x "$to/bin/python"',
        "npm": 'mkdir -p node_modules/.bin; printf "#!/bin/sh\\n" > node_modules/.bin/playwright; chmod +x node_modules/.bin/playwright',
        "node": "exit 0", "ffmpeg": 'echo "ffmpeg version 8"', "ffprobe": "exit 0", "chromium": 'echo "<p>draws</p>"',
    }
    for name, body in fake.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (tools / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CHROMIUM", raising=False)

    def setup(skill: str, *, session: bool) -> list[str]:
        monkeypatch.setenv("NO_PROXY", "oma-gate,localhost" if session else "localhost")
        (tmp_path / "uv.log").write_text("", encoding="utf-8")
        done = subprocess.run(["bash", str(SKILLS / f"functions/{skill}/scripts/setup.sh"), str(tmp_path / "kit")],
                              capture_output=True, text=True, timeout=120, check=False)
        assert done.returncode == 0, done.stdout + done.stderr
        return (tmp_path / "uv.log").read_text(encoding="utf-8").splitlines()

    setup.folder = tmp_path / "kit"
    return setup


@pytest.mark.parametrize("skill", ["screen-tutorial", "clip-make"])
@pytest.mark.parametrize("session", [False, True])
def test_a_kit_gets_a_new_python_only_when_its_own_does_not_run(kit, skill, session):
    first = kit(skill, session=session)
    where = str(kit.folder / ".python") if session else "default"
    assert first == [f"venv {where}", f"pip {where}"]
    assert kit(skill, session=session) == []
    python = kit.folder / ".venv/bin/python"
    python.unlink()
    python.symlink_to("/home/agent/.local/share/uv/python/gone/bin/python3")  # what an ended session leaves
    assert kit(skill, session=session) == first
    assert subprocess.run([python, "-I", "-c", ""], check=False).returncode == 0


@pytest.mark.parametrize("other", [None, "gone", "a-file", "shut", "there"])
def test_the_tutorial_kit_names_a_missing_temporary_folder(kit, tmp_path, monkeypatch, other):
    if other == "shut" and os.geteuid() == 0:
        pytest.skip("root enters any folder")
    (tmp_path / "tools" / "mktemp").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")  # /tmp is closed
    (tmp_path / "tools" / "mktemp").chmod(0o755)
    (tmp_path / "there").mkdir()
    (tmp_path / "a-file").touch()
    (tmp_path / "shut").mkdir(mode=0o200)
    monkeypatch.delenv("TMPDIR", raising=False)
    if other:
        monkeypatch.setenv("TMPDIR", str(tmp_path / other))
    if other == "there":
        assert kit("screen-tutorial", session=True)
    else:
        with pytest.raises(AssertionError, match="MISSING: a folder for temporary files"):
            kit("screen-tutorial", session=True)
        assert not kit.folder.exists(), "it says so before it downloads anything"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize("closed", [False, True])
def test_the_tutorial_kit_takes_a_short_temporary_folder_and_keeps_its_own_where_tmp_is_closed(tmp_path, closed):
    long, short = tmp_path / ("long" * 12), tmp_path / "short"
    long.mkdir()
    short.mkdir()
    made = "throw new Error('EPERM')" if closed else f"return asked === '/tmp/oma-tut-' ? {str(short)!r} : asked"  # not this machine's /tmp
    code = (f"import fs from 'node:fs'; fs.mkdtempSync = asked => {{ {made} }}; "
            f"await import({str(SKILLS / 'functions/screen-tutorial/scripts/kit/lib/env.mjs')!r}); console.log(process.env.TMPDIR)")
    done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", code], env={**os.environ, "TMPDIR": str(long)},
                          capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(long if closed else short)
    assert short.exists() is closed  # the kit takes its own folder away
