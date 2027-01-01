"""Working inside one of OMA's session containers: its one way to the web, and the folder that stays.

A session has no DNS. Its only way out is the web proxy on ``oma-gate``, which looks names up itself and refuses every
address that isn't public. Its home folder ends with it, and the agent's ``saves`` folder is kept. Outside a session
``proxy()`` and ``saves()`` give None, and a script goes on as it does without this file.

Standard library only. Skills are installed one by one, so each skill that needs this file has its own copy; a test keeps
the copies the same.
"""
import hashlib
import importlib
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

GATE = "oma-gate"
NAMED = "OMA_SAVES"  # a Mac has no list of mounts, so OMA's desktop app names the folder that stays
_SAVES = re.compile(r"/oma/agents/[^/]+/saves$")


class NoWeb(OSError):
    """The session itself has no way to the web now. It says nothing about the site."""


class Refused(OSError):
    """The web proxy doesn't connect to this address: it isn't public, or the port isn't one of the web's."""


class NoHost(OSError):
    """The name has no address."""


def _setting(name):
    return os.environ.get(name) or os.environ.get(name.lower()) or ""


def proxy():
    """``(host, port)`` of the session's web proxy, or None outside a session. Only a session names its gate in NO_PROXY,
    so a proxy that the owner of a computer has set is never taken for one that refuses private addresses."""
    if GATE not in (name.strip() for name in _setting("NO_PROXY").split(",")):
        return None
    parts = urlsplit(_setting("HTTPS_PROXY"))
    return (parts.hostname, parts.port) if parts.scheme == "http" and parts.hostname and parts.port else None


def tunnel(host, port, timeout=25):
    """A connection to *host* through the session's web proxy. A plain OSError is about the site: it is down or too slow."""
    way = proxy()
    if way is None:
        raise NoWeb("this is not a session with a web proxy")
    try:
        link = socket.create_connection(way, timeout=timeout)
    except OSError as error:
        raise NoWeb(f"the session's web proxy can't be reached ({error})") from None
    try:
        name = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
        link.sendall(f"CONNECT {name}:{port} HTTP/1.1\r\nHost: {name}:{port}\r\n\r\n".encode("ascii"))
        head = b""
        while not head.endswith(b"\r\n\r\n"):  # byte by byte: what follows belongs to the caller
            byte = link.recv(1)
            if not byte or len(head) > 65536:
                raise NoWeb("the session's web proxy broke off its answer")
            head += byte
        status, _, title = head.split(b"\r\n", 1)[0].decode("latin-1").partition(" ")[2].partition(" ")
        if status != "200":
            raise _problem(status, title, host, port)
        return link
    except UnicodeError:
        link.close()
        raise NoHost(f"{host} is not a valid name") from None
    except BaseException:
        link.close()
        raise


def _problem(status, title, host, port):
    if title in ("Address refused", "Port refused", "Bad request", "Use plain HTTP"):
        return Refused(f"{host}:{port} is not a public web address ({title.lower()})")
    if title == "Host not found":
        return NoHost(f"no address was found for {host}")
    if title in ("Host not reachable", "Host too slow", "Name lookup too slow", "App copy not running"):
        return OSError(f"{host}: {title.lower()}")
    return NoWeb(f"the session's web proxy answered {status} {title}".strip())


def saves(mounts="/proc/self/mounts"):
    """The agent's own ``saves`` folder, or None outside a session. Teammates' folders are there too, but read-only."""
    if proxy() is None:
        return None
    try:
        rows = [row.split(" ") for row in Path(mounts).read_text(encoding="utf-8").splitlines()]
    except OSError:  # no list of mounts, as on a Mac
        named = os.environ.get(NAMED, "")
        return Path(named) if os.path.isabs(named) and os.path.isdir(named) and os.access(named, os.W_OK) else None
    for _, path, _, options, *_ in rows:
        if _SAVES.search(path) and "rw" in options.split(","):
            return Path(re.sub(r"\\([0-7]{3})", lambda found: chr(int(found[1], 8)), path))  # \\040 is a space
    return None


def packages(needed):
    """Make every module of *needed*, ``{module: requirement}``, importable. In a session the image's Python has no
    packages, so they are installed once in ``saves``. Returns False when one is missing and this is no session: the caller
    says what it needs."""
    if _importable(needed):
        return True
    if proxy() is None:
        return False
    requirements = sorted(needed.values())
    kind = f"{sys.version_info.major}.{sys.version_info.minor}-{platform.machine()}-" + hashlib.sha256(" ".join(requirements).encode()).hexdigest()[:10]
    folder = (saves() or Path.home()) / ".python" / kind
    if not folder.is_dir():
        print(f"Installing {', '.join(requirements)} once for this agent ...", file=sys.stderr, flush=True)
        folder.parent.mkdir(parents=True, exist_ok=True)
        fresh = Path(tempfile.mkdtemp(prefix="installing-", dir=folder.parent))
        done = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--target", str(fresh), *requirements],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if done.returncode:
            shutil.rmtree(fresh, ignore_errors=True)
            raise SystemExit(f"{', '.join(requirements)} could not be installed: {done.stderr.strip()[-800:]}")
        try:
            fresh.rename(folder)
        except OSError:  # another run was faster
            shutil.rmtree(fresh, ignore_errors=True)
    sys.path.insert(0, str(folder))
    importlib.invalidate_caches()
    return _importable(needed)


def _importable(modules):
    try:
        for name in modules:
            importlib.import_module(name)
    except ImportError:
        return False
    return True
