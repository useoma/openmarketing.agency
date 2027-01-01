"""The parts of the desktop sandbox that need no sandbox: a command's output, its progress and held time, and what a failed
start or end leaves behind."""

from __future__ import annotations

import json
import os
import runpy
import select
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.terminal_env_provider import ScriptBackend, ShellScript
from hermes_cli.oma_broker.protocol import PASS_ENV
from plugins.oma_session_sandbox import backend as shared_backend
from plugins.oma_session_sandbox.desktop import channel as channel_module
from plugins.oma_session_sandbox.desktop import gate as gate_module
from plugins.oma_session_sandbox.desktop import limits
from plugins.oma_session_sandbox.desktop import provider as provider_module
from plugins.oma_session_sandbox.desktop.backend import DesktopBackend, DesktopCommand
from plugins.oma_session_sandbox.desktop.channel import Channel
from plugins.oma_session_sandbox.desktop.gate import Gates
from plugins.oma_session_sandbox.desktop.launcher import DesktopLauncher
from plugins.oma_session_sandbox.desktop.records import Records
from plugins.oma_session_sandbox.desktop.relay import Relay
from plugins.oma_session_sandbox.desktop.session.programs import Program
from plugins.oma_session_sandbox.passes import COMMAND_ENV
from plugins.oma_session_sandbox.settings import SandboxError
from terminal_backends import environment, streams
from terminal_backends.process_registry import ProcessRegistry
from tests.terminal_backends import test_drain_high_fd
from tests.waiting import wait_until

REPO = Path(__file__).resolve().parents[3]
PART = "hermes_cli.oma_desktop"
high_fds = test_drain_high_fd.high_fds
ORIGIN = SimpleNamespace(profile="default", task_id="t_1")


class Ear:
    def __init__(self, fails: bool = False) -> None:
        self.heard, self.fails = b"", fails

    def hear(self, printed: bytes) -> None:
        self.heard += printed
        if self.fails:
            raise ValueError("a line it can't read")

    def due(self) -> float | None:
        return None


def _relay(ear) -> tuple[Relay, int]:
    source, write = os.pipe()
    return Relay(source, ear), write


def _read(file: int) -> bytes:
    with os.fdopen(file, "rb") as output:
        return output.read()


@pytest.mark.parametrize("fails", [False, True])
def test_every_byte_comes_through_whatever_the_listener_does(fails):
    ear = Ear(fails)
    relay, write = _relay(ear)
    printed = os.urandom(1_000_000) + b"\xc3"

    def write_all() -> None:
        with os.fdopen(write, "wb") as command:
            command.write(printed)

    threading.Thread(target=write_all).start()
    assert _read(relay.output) == printed
    ended = threading.Event()
    relay.ended(ended.set)
    relay.ended(ended.set)  # the session may end at the same time
    assert ended.wait(5) and (fails or ear.heard == printed)


def test_the_end_of_a_command_comes_after_all_that_it_printed():
    for _ in range(50):
        relay, write = _relay(Ear())
        os.write(write, b"last words")
        ended = threading.Event()
        relay.ended(ended.set)
        assert ended.wait(5)
        os.set_blocking(relay.output, False)
        assert os.read(relay.output, 100) == b"last words"  # what it left running still has the other end
        os.close(write)
        os.close(relay.output)


def test_nobody_has_to_read_what_is_left_running():
    relay, write = _relay(Ear())
    ended = threading.Event()
    relay.ended(ended.set)
    assert ended.wait(5)
    os.close(relay.output)
    os.write(write, b"more")

    def refused() -> bool:
        try:
            return not os.write(write, b"more")
        except BrokenPipeError:  # as without the relay
            return True

    wait_until(refused, timeout=5)
    os.close(write)


def test_a_new_value_is_shown_at_most_once_a_second():
    now, shown = [0.0], []
    progress = limits.Progress(SimpleNamespace(feed=lambda text: int(text) if text else None), shown.append, lambda: now[0])
    assert progress.due() is None
    for at, printed, wait, so_far in ((0.0, b"1", None, [1]), (0.25, b"2", 0.75, [1]), (0.5, b"3", 0.5, [1]), (1.0, b"3", None, [1, 3]),
                                      (1.1, b"3", None, [1, 3]), (5.0, b"", None, [1, 3, None])):
        now[0] = at
        progress.hear(printed)
        assert progress.due() == wait and shown == so_far


@pytest.mark.parametrize("mark", [None, "", "a-mark"])
def test_the_app_can_tell_which_of_its_runs_a_command_belongs_to(monkeypatch, tmp_path, mark):
    monkeypatch.delenv("OMA_DESKTOP_RUN", raising=False)
    if mark is not None:
        monkeypatch.setenv("OMA_DESKTOP_RUN", mark)
    records = Records(tmp_path, "run")
    records.write("one", Program(200, 9, 8, 1_700_000_000_250_000, 100, 200), "render", ORIGIN, None)
    records.progress("one", 40)  # it is written again
    row = json.loads((tmp_path / "commands" / "run-one.json").read_text())
    assert row.get("run") == (mark or None) and ("run" in row) == bool(mark)


def test_a_value_that_comes_late_brings_no_ended_command_back(tmp_path):
    records = Records(tmp_path, "run")
    records.write("one", Program(200, 9, 8, 1_700_000_000_250_000, 100, 200), "render", ORIGIN, None)
    records.progress("one", 40)
    row = json.loads((tmp_path / "commands" / "run-one.json").read_text())
    assert (row["id"], row["pid"], row["pgid"], row["progress"]) == ("run-one", 200, 200, 40)
    assert row["startedAt"] == "2023-11-14T22:13:20.250000Z"
    records.remove("one")
    records.progress("one", 50)
    assert list((tmp_path / "commands").iterdir()) == []


@pytest.mark.parametrize("env, part, held", [
    ("1", SimpleNamespace(held_seconds=lambda record: 7.0 if record == "run-one" else 0.0, ProgressReader=object), 7.0),
    ("1", None, 0.0),  # it isn't there: None makes the import fail
    ("", SimpleNamespace(), 0.0)])  # it is there, but this isn't the desktop: asking it would fail
def test_without_the_other_part_a_command_has_neither(monkeypatch, env, part, held):
    monkeypatch.setenv("OMA_DESKTOP", env)
    monkeypatch.setitem(sys.modules, PART, part)
    assert limits.held_seconds("run-one") == held
    assert (limits.progress(lambda _: None) is None) == (held == 0.0)


PROGRAM = Program(200, 9, 8, 1_700_000_000_250_000, 100, 200)


@pytest.fixture
def backend(tmp_path):
    """The backend of a session without a sandbox: ``answer`` is what the sandbox says runs."""
    made = object.__new__(DesktopBackend)
    records = Records(tmp_path, "run")
    made._launcher = SimpleNamespace(records=records, builder=SimpleNamespace(known=lambda box, command, pid: PROGRAM))
    made._listed, made._origin, made._fixed_origin, made._opened = set(), ORIGIN, True, SimpleNamespace(campaign=None)
    made.answer = frozenset
    made._box = SimpleNamespace(
        temp=tmp_path, home=tmp_path, environment={}, watch=SimpleNamespace(let_go=lambda command: False),
        channel=SimpleNamespace(commands=lambda: made.answer(), start=lambda *found: found[6](200)))
    made.on_the_list = lambda: {path.stem.partition("-")[2] for path in (tmp_path / "commands").glob("*")}
    made.run = lambda command: made._exec("", ShellScript("true", False, 1, None), {COMMAND_ENV: command, PASS_ENV: "a-pass"})
    return made


def test_a_command_that_starts_while_oma_asks_what_runs_stays_on_the_list(backend):
    def meanwhile() -> frozenset[str]:
        backend.run("two")
        return frozenset()  # the sandbox had answered before

    backend.run("one")
    backend.answer = meanwhile
    list_ids = backend._new_keeper()._list_ids
    assert list_ids() == frozenset() and backend.on_the_list() == {"two"}
    backend.answer = lambda: frozenset(["two"])
    assert list_ids() == {"two"} and backend.on_the_list() == {"two"}
    backend.answer = frozenset
    assert list_ids() == frozenset() and backend.on_the_list() == set()


def test_a_command_that_ends_while_it_is_put_on_the_list_comes_off_it(backend, monkeypatch):
    list_ids, write = backend._new_keeper()._list_ids, backend.records.write
    monkeypatch.setattr(backend.records, "write", lambda *found: (list_ids(), write(*found)))
    backend.run("one")
    list_ids()
    assert backend.on_the_list() == set()


@pytest.mark.parametrize("asked", ["npm run dev -- --port 20001", "echo 'a b' && echo \"$HOME\"\nsleep 5", "nohup bash -lc 'x' &"])
def test_a_background_command_is_listed_as_the_agent_wrote_it(backend, tmp_path, asked):
    """Hermes' own registry wraps it, so this fails when it does that in another way."""
    runs = []
    env = SimpleNamespace(get_temp_dir=lambda: f"/private/var/folders/{'x' * 60}/a b",
                          execute=lambda command, **_: runs.append(command) or {"output": "123", "returncode": 0})
    registry = ProcessRegistry()
    registry._track_started = lambda *_: None
    registry.spawn_via_env(env, asked)
    assert backend.prepare(runs[0], "/").endswith(runs[0])  # what runs is the same
    backend.run("one")
    backend.prepare(asked, "/")
    backend.run("two")
    shown = [json.loads(path.read_text())["command"] for path in (tmp_path / "commands").iterdir()]
    assert shown == [asked, asked]


@pytest.mark.parametrize("fixed, card", [(False, "t_2"), (True, "t_1")])
def test_a_command_is_listed_under_the_card_its_pass_is_for(backend, monkeypatch, tmp_path, fixed, card):
    asked, now = [], SimpleNamespace(profile="default", task_id="t_2", chat_session_id="chat")
    monkeypatch.setattr(shared_backend, "current_origin", lambda: now)
    backend._launcher.broker = SimpleNamespace(open_pass=lambda session, origin: asked.append(origin.task_id))
    backend._ready, backend._fixed_origin, backend._opened.session = True, fixed, "s1"
    backend._origin = SimpleNamespace(profile="default", task_id="t_1", chat_session_id="chat")
    backend._pass()
    backend.run("one")
    listed, = (tmp_path / "commands").iterdir()
    assert [json.loads(listed.read_text())["card"]] == asked == [card]


@pytest.fixture
def launcher(tmp_path):
    made, folder = object.__new__(DesktopLauncher), tmp_path / "sessions"
    folder.mkdir()
    made._sessions, made._names, made._lock, made._cleaning, made._cleaned = folder, set(), threading.Lock(), threading.Lock(), False
    made.records, made.runs = SimpleNamespace(clean_up=lambda alive: None), SimpleNamespace(id="this", alive=lambda run: False)
    made.looked = []
    made.builder = SimpleNamespace(remove_left=lambda folder: made.looked.append(folder.name) or True)
    return made


def test_a_session_that_ends_during_a_cleanup_gets_the_next_one(launcher):
    (launcher._sessions / "dead-1").mkdir()
    (launcher._sessions / "this-1").mkdir()  # something of it still runs
    launcher._names.add("this-1")
    look = launcher.builder.remove_left
    launcher.builder.remove_left = lambda folder: launcher._drop(launcher._sessions / "this-1") or look(folder)
    launcher.clean_up()
    assert launcher.looked == ["dead-1"]
    launcher.builder.remove_left = look
    launcher.clean_up()
    assert sorted(launcher.looked) == ["dead-1", "dead-1", "this-1"]
    launcher.clean_up()
    assert len(launcher.looked) == 3


def test_a_cleanup_that_fails_is_done_again(launcher):
    (launcher._sessions / "dead-1").mkdir()

    def fail(folder: Path) -> bool:
        raise SandboxError("macOS doesn't answer")

    look, launcher.builder.remove_left = launcher.builder.remove_left, fail
    with pytest.raises(SandboxError):
        launcher.clean_up()
    launcher.builder.remove_left = look
    launcher.clean_up()
    assert launcher.looked == ["dead-1"]


def test_a_folder_that_goes_during_the_look_is_not_a_left_one(launcher):
    """A new session may get its name before the cleanup comes to it."""
    launcher._names.add("this-1")

    def ends() -> list[Path]:
        launcher._names.discard("this-1")
        return [Path("this-1"), Path("dead-1")]

    launcher._sessions = SimpleNamespace(iterdir=ends)
    assert [folder.name for folder in launcher._left_over()] == ["dead-1"]


def _gates() -> Gates:
    return Gates(REPO / "oma" / "images" / "session" / "bin" / "oma-gate", 1, 1)


def test_a_way_out_that_is_made_too_late_is_not_made(monkeypatch):
    """Nobody would close it, and it adds the session's token."""
    gates, made = _gates(), []
    code = gates._load()
    bind = code.bind
    monkeypatch.setattr(code, "bind", lambda *found: made.append(bind(*found)) or made[-1])
    gate, busy = gates.open("a-token"), threading.Event()
    monkeypatch.setattr(gate_module, "_ANSWER_S", 0.1)
    gates._loop.call_soon_threadsafe(busy.wait, 10)
    with pytest.raises(SandboxError, match="did not answer"):
        gates.open("another-token")
    busy.set()
    monkeypatch.setattr(gate_module, "_ANSWER_S", 10)
    gate.renew("a-new-token")  # it comes after all that was left to do
    assert len(made) == 2 and gate.alive()
    gates.close(gate)
    gates.free(gate.ports)


def test_a_way_out_that_has_stopped_gets_no_new_token():
    gates = _gates()
    gate = gates.open("a-token")
    gates.close(gate)
    with pytest.raises(SandboxError, match="has stopped"):
        gate.renew("a-new-token")
    gates.free(gate.ports)


def test_a_way_out_that_was_only_half_made_leaves_no_open_port(monkeypatch):
    gates = _gates()
    code = gates._load()
    bind, made = code.bind, []

    def once(host: str, port: int) -> socket.socket:
        if made:
            raise OSError(48, "Address already in use")
        made.append(bind(host, port))
        return made[0]

    monkeypatch.setattr(code, "bind", once)
    with pytest.raises(SandboxError, match="already in use"):
        gates.open("a-token")
    assert made[0].fileno() == -1


@pytest.mark.parametrize("ear", [None, "listens"])
def test_a_command_that_oma_ends_says_why_after_all_it_printed(ear):
    output, write = os.pipe()
    running = channel_module.Running(output, write, Ear() if ear else None)
    os.write(write, b"first\n")
    running.explain("OMA ended this.")
    running.end(-15)
    assert running.stdout.read() == "first\n\nOMA ended this.\n" and running.wait(5) == -15


def test_a_reader_that_is_stuck_holds_nothing_up():
    output, write = os.pipe()
    os.set_blocking(write, False)
    with pytest.raises(BlockingIOError):
        while True:
            os.write(write, b"x" * 4096)
    os.set_blocking(write, True)
    running = channel_module.Running(output, write, None)
    running.explain("OMA ended this.")
    running.end(-9)  # returns, without the word
    assert running.wait(1) == -9
    running.close()


@pytest.fixture
def high_files(high_fds):
    """This process has so many files open that ``select.select`` takes none of the next ones."""
    file = os.open(os.devnull, os.O_RDONLY)
    with pytest.raises(ValueError, match="out of range"):
        select.select([file], [], [], 0)
    os.close(file)


@pytest.mark.platforms("posix")
def test_a_process_with_many_files_open_still_says_why_a_command_ended(high_files, monkeypatch, tmp_path):
    """Through a session's channel, where a fault would end the whole session."""
    channel, ear = Deaf(monkeypatch, tmp_path).channel, Ear()
    for name, listener in (("one", None), ("two", ear)):
        output, write = os.pipe()
        channel._commands[name] = running = channel_module.Running(output, write, listener)
        os.write(write, b"first\n")
        channel.explain([name], "OMA ended this.")
        channel._hear({"id": name, "code": -9})
        assert write > 1023 and running.wait(5) == -9 and running.stdout.read() == "first\n\nOMA ended this.\n"
        running.close()
    assert ear.heard.startswith(b"first") and channel.alive()
    test_a_reader_that_is_stuck_holds_nothing_up()
    session = Pipes()
    session.end()
    assert session.stream.communicate(b"", timeout=5) == (b"", b"")
    channel.close()


def test_the_end_of_a_program_may_come_a_moment_after_all_it_printed():
    session = Pipes()
    for file in session.its:
        os.close(file)
    threading.Timer(0.3, session.stream.end, (0,)).start()
    assert session.stream.communicate(timeout=0.1) == (b"", b"") and session.stream.returncode == 0


@pytest.mark.parametrize("error, said", [
    (OSError(24, "Too many open files"), "This command could not be started: Too many open files."),
    (OSError("no room"), "This command could not be started: no room."),
    (OSError(), "This command could not be started: the system gave no reason."),
    (FileNotFoundError(2, "No such file or directory", "/a/404"), "This command could not be started: No such file or directory.")])
def test_a_command_that_the_system_refuses_says_why(backend, error, said):
    def refuse(*_) -> None:
        raise error

    backend._box.channel.start = refuse
    with pytest.raises(SandboxError) as told:
        backend.run("one")
    assert told.value.reason == said and backend.on_the_list() == set()


class Deaf:
    """A first program of a session that says it is ready, and then nothing. It ends by itself."""

    def __init__(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr(channel_module, "_START_S", 5.0)
        code = "import socket, sys, time; s = socket.socket(fileno=int(sys.argv[1])); s.sendall(b'{\"ready\": true}\\n'); time.sleep(3)"
        self.channel = Channel([sys.executable, "-I", "-c", code], dict(os.environ), tmp_path)
        self.channel.wait_ready()


def test_a_command_without_an_answer_is_given_up(monkeypatch, tmp_path):
    channel = Deaf(monkeypatch, tmp_path).channel
    monkeypatch.setattr(channel_module, "_START_S", 0.1)
    with open(os.devnull, "rb") as nothing, pytest.raises(SandboxError, match="no answer"):
        channel.start("one", ["true"], {}, tmp_path, nothing.fileno(), None, lambda pid: True, Ear())
    assert channel._commands == {}
    channel.close()


def test_a_sandbox_that_nobody_can_hear_ends_itself(monkeypatch, tmp_path):
    started, popen = [], channel_module.subprocess.Popen
    monkeypatch.setattr(channel_module.subprocess, "Popen", lambda *found, **more: started.append(popen(*found, **more)) or started[0])

    def fail() -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(channel_module, "spawn_context_thread", lambda work, name: SimpleNamespace(start=fail))
    code = "import socket, sys; socket.socket(fileno=int(sys.argv[1])).recv(1)"  # until the other end closes
    with pytest.raises(RuntimeError) as error:
        Channel([sys.executable, "-I", "-c", code], dict(os.environ), tmp_path)
    assert started[0].wait(10) == 0 and error  # as long as the error is known, so is the channel: nothing else closes it


def test_what_a_sandbox_said_last_is_why_it_did_not_start(tmp_path):
    code = "import sys; print('a warning\\n' * 1000, 'the reason', sep='', file=sys.stderr)"
    channel = Channel([sys.executable, "-I", "-c", code], dict(os.environ), tmp_path)
    with pytest.raises(SandboxError, match="did not start: the reason$"):
        channel.wait_ready()
    channel.close()
    with pytest.raises(SandboxError, match=r"did not start\.$"):  # as when the session is closed while someone still waits for it
        channel.wait_ready()


@pytest.mark.parametrize("way", ["it ends", "no program", "no thread"])
def test_no_file_stays_open_for_a_sandbox_that_is_gone(monkeypatch, tmp_path, way):
    files, make = [], channel_module.tempfile.TemporaryFile
    monkeypatch.setattr(channel_module.tempfile, "TemporaryFile", lambda: files.append(make()) or files[-1])

    def fail() -> None:
        raise RuntimeError("can't start new thread")

    if way == "it ends":
        Channel([sys.executable, "-I", "-c", ""], dict(os.environ), tmp_path).close()
    elif way == "no program":
        with pytest.raises(SandboxError, match="No such file"):
            Channel([str(tmp_path / "none")], dict(os.environ), tmp_path)
    else:
        monkeypatch.setattr(channel_module, "spawn_context_thread", lambda work, name: SimpleNamespace(start=fail))
        with pytest.raises(RuntimeError):
            Channel([sys.executable, "-I", "-c", ""], dict(os.environ), tmp_path)
    assert [file.closed for file in files] == [True]


class Pipes:
    """A session in which a program with open pipes runs, or seems to."""

    def __init__(self) -> None:
        (its_input, write), (read, its_output), (read_errors, its_errors) = os.pipe(), os.pipe(), os.pipe()
        self.its, self.ended = [its_input, its_output, its_errors], 0
        self.stream = channel_module.Stream(write, read, read_errors, self.end)

    def end(self) -> None:
        self.ended += 1
        for file in self.its:
            os.close(file)
        self.stream.end(-9)

    def exec_prefix(self, **_) -> list[str]:
        return []

    def open_stream(self, argv, *, stderr) -> channel_module.Stream:
        return self.stream

    def closed(self) -> bool:
        return all(pipe.closed for pipe in (self.stream.stdin, self.stream.stdout, self.stream.stderr))


def test_a_program_that_takes_too_long_is_ended_and_its_pipes_are_closed():
    session = Pipes()
    with pytest.raises(subprocess.TimeoutExpired) as error:
        streams.run_in(session, ["sleep", "60"], timeout=0.1)
    wait_until(session.closed, timeout=5)
    assert session.ended == 1 and error  # as long as the error is known, so is the stream: nothing else closes it


@pytest.mark.parametrize("threads", [0, 1, 2])
def test_a_program_that_nobody_can_read_is_ended_and_its_pipes_are_closed(monkeypatch, threads):
    session, left, spawn = Pipes(), [None] * threads, channel_module.spawn_context_thread

    def fail() -> None:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(channel_module, "spawn_context_thread", lambda work, **more: spawn(work, **more)
                        if left and left.pop() is None else SimpleNamespace(start=fail))
    with pytest.raises(RuntimeError) as error:
        streams.run_in(session, ["true"])
    wait_until(session.closed, timeout=5)
    assert session.ended == 1 and error


def test_a_reader_that_fails_names_the_fault():
    class Closed:
        def read(self) -> bytes:
            raise ValueError("read of closed file")

        def close(self) -> None: ...

    (its_input, write), (read, its_output) = os.pipe(), os.pipe()
    for file in (its_input, its_output):
        os.close(file)
    stream = channel_module.Stream(write, read, None, lambda: None)
    stream.end(0)
    stream.stdout.close()
    stream.stdout = Closed()
    with pytest.raises(ValueError, match="closed file"):
        stream.communicate(timeout=5)


def test_a_command_that_never_reached_the_sandbox_is_ended_once(monkeypatch, tmp_path):
    channel, ends, end = Deaf(monkeypatch, tmp_path).channel, [], channel_module.Running.end
    monkeypatch.setattr(channel_module.Running, "end", lambda self, code: ends.append(code) or end(self, code))
    send = channel._send

    def fail(*_) -> None:
        raise BrokenPipeError

    channel._send = fail
    with open(os.devnull, "rb") as nothing, pytest.raises(SandboxError, match="ended while a command was starting"):
        channel.start("one", ["true"], {}, tmp_path, nothing.fileno(), None, lambda pid: True)
    assert channel._commands == {}
    channel._send = send
    channel.close()
    assert ends == [-9]


def test_a_session_that_does_not_end_keeps_nothing_open_here(monkeypatch, tmp_path):
    channel = Deaf(monkeypatch, tmp_path).channel
    monkeypatch.setattr(channel_module, "_END_S", 0.1)
    assert channel.close() is False
    assert channel._socket.fileno() == -1 and not channel._reader.is_alive()
    channel._process.wait(10)


@pytest.mark.platforms("macos")
def test_inside_a_program_that_the_system_does_not_confirm_never_gets_its_word(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(limits.__file__).with_name("session")))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    from plugins.oma_session_sandbox.desktop.session import inside as module

    first = Program(os.getpid(), 100, 1, 0, 1, os.getpid())
    table = SimpleNamespace(ask=lambda pid: first if pid == os.getpid() else None, programs=lambda: [first])
    here, there = socket.socketpair()
    inside, ran, started, popen = module.Inside(there, table), tmp_path / "ran", [], subprocess.Popen
    monkeypatch.setattr(module.subprocess, "Popen", lambda *found, **more: started.append(popen(*found, **more)) or started[-1])
    files = [os.open(os.devnull, os.O_RDWR), os.open(os.devnull, os.O_RDWR)]
    inside.start({"id": "one", "argv": ["/usr/bin/touch", str(ran)], "env": {}, "cwd": str(tmp_path), "script": None}, files)
    assert "doesn't confirm" in json.loads(here.makefile().readline())["error"]
    assert inside.waiting == {} and inside.running == set()
    assert started[0].wait(10) == 126 and not ran.exists()
    here.close()
    there.close()


def test_the_shell_names_a_folder_that_the_system_will_not_name(monkeypatch, tmp_path):
    def refused():
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "getcwd", refused)  # as macOS does in a folder that may not be listed
    runpy.run_path(str(Path(channel_module.__file__).parent / "session" / "preload" / "oma_folder.py"))
    monkeypatch.setenv("PWD", str(tmp_path))
    assert os.getcwd() == str(tmp_path.resolve())
    for wrong in (str(tmp_path.parent), str(tmp_path / "gone"), ".", ""):
        monkeypatch.setenv("PWD", wrong)
        with pytest.raises(PermissionError):
            os.getcwd()


class OneCommand(ScriptBackend):
    """A session with one command. The command has ended, and another program of the Mac has its number now."""

    scratch = home = "/"
    recreated = False
    STRANGER = 4_000_000  # no Mac gives numbers this high

    def __init__(self) -> None:
        self.ended: list[str] = []

    def start(self, request) -> DesktopCommand:
        client = SimpleNamespace(pid=self.STRANGER, stdout=None, returncode=None, poll=lambda: None, kill=lambda: None)
        return DesktopCommand(client, self, "one")

    def kill(self, command: str) -> None:
        self.ended.append(command)

    def start_folder(self, cwd: str) -> str:
        return cwd

    def ready(self) -> None: ...
    def exec_prefix(self) -> list[str]: ...
    def busy(self) -> bool: ...
    def open_stream(self) -> None: ...


@pytest.mark.parametrize("way", ["its limit", "an exit"])
def test_the_hard_limit_never_ends_a_program_by_its_number(monkeypatch, way):
    backend, sent, stuck = OneCommand(), [], threading.Event()
    monkeypatch.setattr(environment.BaseEnvironment, "init_session", lambda self: None)
    monkeypatch.setattr(environment, "_EXECUTE_WAIT_BOUND_GRACE_S", 0.05)
    monkeypatch.setattr(provider_module, "DesktopBackend", lambda *_, **__: backend)
    monkeypatch.setattr(provider_module.DesktopProvider, "_launcher", lambda self: None)
    for name in ("agent.deadline.kill_process_tree", "os.kill", "os.killpg"):  # none of them is real
        monkeypatch.setattr(name, lambda *found, name=name, **_: sent.append((name, *found)))
    shell = provider_module.DesktopProvider()._open(ORIGIN, "card", cwd="/", timeout=1, fixed_origin=False)

    def wait(*_, **__):
        if way == "an exit":
            raise SystemExit
        stuck.wait(20)

    shell._wait_for_process = wait
    if way == "an exit":
        with pytest.raises(SystemExit):
            shell.execute("true", timeout=1)
    else:
        assert shell.execute("true", timeout=0.2)["returncode"] == 124
    stuck.set()
    assert backend.ended == ["one"] and sent == []
