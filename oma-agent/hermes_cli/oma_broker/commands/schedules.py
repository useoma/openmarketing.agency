"""``hermes cron ...``: an agent's own schedules.

The runner always names the caller's own profile, so a command only ever reaches that profile's schedules. Scripts arrive
as contents and are kept in ``<home>/scripts/agent/`` under a name that holds their hash, so changing one schedule never
changes what another runs. Whoever runs a schedule must treat that folder as written by an agent, which means in a
container while sandboxing is on. Nothing here starts a run in the broker: ``run`` puts it in the gateway's queue.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from hashlib import sha256
from itertools import pairwise
import json
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any

from hermes_cli.oma_files import files
from terminal_backends import sandbox_required

from ..protocol import Caller, Event, FilePart, Refused, Request, Rule
from ..runner import run_command, run_hermes
from ..table import Args, FileArg, everyone, find, own_profile

MIN_MINUTES = 10
MAX_JOBS = 20
MAX_SCRIPT = 256 * 1024
_SUFFIXES = (".py", ".sh", ".bash")
_WINDOWS_SUFFIXES = (".py", ".ps1")
_FOLDER = "agent"
_RESERVED = "oma:"  # names OMA gives the schedules it takes from a campaign's plan
_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_LOOK_AHEAD = 300  # runs compared for the shortest gap: at least two days of any schedule that is slow enough
_STORES = ("jobs.json", "oma-control-jobs.json")  # the second holds a stopped campaign's schedules
_locks: defaultdict[Path, threading.Lock] = defaultdict(threading.Lock)  # one per agent

REFUSED = {
    ("tick",): "The gateway runs due schedules.",
}


# ---------------------------------------------------------------------------- checks

def _change(caller: Caller, args: Args) -> None:
    if caller.subagent:
        raise Refused("A subagent can't change schedules. Leave it to the agent that started you.")


def _save(caller: Caller, args: Args) -> None:
    """``create`` and ``edit``: when it runs, what it runs and who hears about it."""
    _change(caller, args)
    for schedule in args.values("--schedule"):
        check_schedule(schedule)
    if any(name.strip().lower().startswith(_RESERVED) for name in args.values("--name")):
        raise Refused(f"A name can't start with {_RESERVED}")
    for option in ("--deliver", "--failure-deliver"):
        for target in args.values(option):
            _delivery(caller, target)
    for url in args.values("--monitor-url"):
        if url and not url.lower().startswith(("http://", "https://")):
            raise Refused("--monitor-url needs a web address.")
    for option in ("--skill", "--add-skill"):
        for skill in args.values(option):
            if skill.startswith(("/", "~")) or ".." in skill:
                raise Refused(f"Name a skill, not a file: {skill!r}")


def _create(caller: Caller, args: Args) -> None:
    _save(caller, args)
    if args.positionals:
        check_schedule(args.positionals[0])


def _edit(caller: Caller, args: Args) -> None:
    _save(caller, args)
    _not_managed(caller, args)


def _not_managed(caller: Caller, args: Args) -> None:
    """OMA writes some schedules itself, from the campaign's plan. Changing the copy here would not last."""
    _change(caller, args)
    named = args.positionals[0].lower() if args.positionals else ""
    for job in _jobs(caller.session.home):
        if named in (str(job.get("id", "")).lower(), str(job.get("name") or "").lower()) and _managed(job):
            raise Refused(f"OMA keeps the schedule {job.get('name') or job.get('id')!r} itself. Change it in the "
                          "campaign's plan. You can pause, resume or run it here.")


def _managed(job: dict) -> bool:
    return (bool(job.get("oma_job_id")) or str(job.get("id", "")).startswith("oma-")
            or str(job.get("name") or "").startswith(_RESERVED))


def check_schedule(text: str) -> None:
    """Refuse a schedule that isn't one, or that runs more often than every ``MIN_MINUTES``."""
    from cron.jobs import parse_schedule

    try:
        schedule = parse_schedule(text)
    except ValueError as error:
        raise Refused(str(error)) from None
    gap = _shortest_gap(schedule)
    if gap is not None and gap < MIN_MINUTES * 60:
        raise Refused(f"{text!r} runs too often. Leave at least {MIN_MINUTES} minutes between two runs.")


def _shortest_gap(schedule: dict) -> float | None:
    """Seconds between the two closest runs, or None for one run."""
    if schedule["kind"] == "interval":
        return schedule["minutes"] * 60
    if schedule["kind"] != "cron":
        return None
    from datetime import datetime
    from croniter import CroniterError, croniter

    runs = croniter(schedule["expr"], datetime(2026, 1, 1))
    times: list[float] = []
    try:
        for _ in range(_LOOK_AHEAD):
            times.append(runs.get_next(float))
    except CroniterError:  # a date that never comes, such as 30 February
        raise Refused(f"{schedule['expr']!r} never runs.") from None
    except OSError:  # Windows counts no further than the year 3000, and only a rare schedule gets there
        pass
    return min(later - earlier for earlier, later in pairwise(times))


def _delivery(caller: Caller, value: str) -> None:
    """A target in another agent's chat makes that agent answer, so it can only be the caller's own."""
    me = own_profile(caller)
    for target in value.split(","):
        kind, _, rest = target.strip().partition(":")
        other = rest if kind.lower() == "bot-chat" else rest.partition("@")[2] if kind.lower() == "room" else ""
        if other and other.strip().lower() != me:
            raise Refused(f"A schedule can't write to another agent ({other}).")


# ---------------------------------------------------------------------------- the caller's schedules

def _jobs(home: Path) -> list[dict]:
    jobs = []
    for name in _STORES:
        try:
            data = json.loads(_store(home, name).read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            raise Refused("Your schedules can't be read. Tell the owner.", 1) from None
        found = data.get("jobs") if isinstance(data, dict) else data
        jobs += [job for job in found if isinstance(job, dict)] if isinstance(found, list) else []
    return jobs


def _store(home: Path, *parts: str) -> Path:
    from hermes_cli.oma_workspace.paths import managed_path

    return managed_path(home, "cron", *parts)


def _room_for_one(caller: Caller) -> None:
    kept = [job for job in _jobs(caller.session.home) if job.get("state") != "completed" and not _managed(job)]
    if len(kept) >= MAX_JOBS:
        raise Refused(f"You have {len(kept)} schedules, and {MAX_JOBS} is the most. Remove one you no longer need.")


# ---------------------------------------------------------------------------- running

def _run_saving(caller: Caller, request: Request) -> Iterator[Event]:
    """``create`` and ``edit``, one at a time: the limit is counted and the scripts are kept before the job is saved."""
    rule, parsed = find(request, caller)
    with _locks[caller.session.home]:
        if rule.words[1] in ("create", "add"):
            _room_for_one(caller)
        kept = [_keep_script(caller, token, request) if isinstance(token, FileArg) else token for token in parsed.argv]
        yield from run_hermes(caller, request, kept)
        _drop_unused(caller.session.home)


def _run_removing(caller: Caller, request: Request) -> Iterator[Event]:
    with _locks[caller.session.home]:
        yield from run_command(caller, request)
        _drop_unused(caller.session.home)


def _keep_script(caller: Caller, token: FileArg, request: Request) -> str:
    """Save the script's contents and return the argument that names the copy."""
    part = request.files.get(token.path, FilePart(missing=True))
    if part.missing or part.data is None:
        raise Refused(f"There is no script {token.path}. Give the path of a file in your work folder.")
    name = _NAME.sub("-", token.path.rpartition("/")[2]).lstrip(".-")
    suffixes = _WINDOWS_SUFFIXES if sandbox_required.powershell() else _SUFFIXES
    if not name.endswith(suffixes):
        raise Refused(f"A script is a file ending in {', '.join(suffixes)}.")
    if len(part.data) > MAX_SCRIPT:
        raise Refused(f"A script can be {MAX_SCRIPT // 1024} KB at most.")
    folder = _scripts(caller.session.home)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    kept = f"{sha256(part.data).hexdigest()[:16]}-{name[-80:]}"
    target, stage = folder / kept, folder / f".{kept}.{os.getpid()}"
    if target.is_symlink() or not target.is_file() or target.read_bytes() != part.data:
        stage.unlink(missing_ok=True)
        fd = files.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | files.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(part.data)
        os.replace(stage, target)
    return f"{token.prefix}{_FOLDER}/{kept}"


def _scripts(home: Path) -> Path:
    from hermes_cli.oma_workspace.paths import managed_path

    try:
        return managed_path(home, "scripts", _FOLDER)
    except ValueError:
        raise Refused("The folder for scripts isn't safe to use. Tell the owner.", 1) from None


def _drop_unused(home: Path) -> None:
    """Delete kept scripts that no schedule names any more."""
    try:
        used = {Path(str(job.get(key) or "")).name for job in _jobs(home) for key in ("script", "monitor_script")}
        for file in _scripts(home).iterdir():
            if file.name not in used:
                file.unlink()
    except (OSError, Refused):
        pass  # nothing was kept yet, or a schedule can't be read: then every script stays


def _queue(caller: Caller, request: Request) -> Iterator[Event]:
    """``run``: the gateway starts it. The real command would run the agent and its script inside the broker."""
    _, parsed = find(request, caller)
    yield from run_hermes(caller, request, ("--run-module", __name__, *parsed.args.positionals))


def main(argv: list[str] | None = None) -> int:
    from cron.jobs import AmbiguousJobReference, is_job_runnable, resolve_job_ref, trigger_job

    named = (sys.argv[1:] if argv is None else argv)[:1]
    try:
        job = resolve_job_ref(named[0]) if named else None
        if job is None:
            raise ValueError("Job not found. `hermes cron list` shows your schedules.")
        if not is_job_runnable(job) and job.get("state") != "completed":
            raise ValueError("This job is paused. Resume it first.")
        trigger_job(job["id"])
    except (AmbiguousJobReference, ValueError) as error:
        print(f"Failed to run job: {error}", file=sys.stderr)
        return 1
    print(f"Queued job: {job.get('name') or job['id']} ({job['id']})\n  The gateway starts it within a minute. "
          "See the result with: hermes cron runs")
    return 0


# ---------------------------------------------------------------------------- the list

_SAVED = ("--name --deliver --failure-deliver --repeat --catch-up --skill --script --monitor-script --monitor-url "
          "--timezone --grace-minutes --jitter-seconds")
_FILES = frozenset({"--script", "--monitor-script"})
# Left out on purpose: --workdir and --interpreter name folders and programs on the host, and the owner chooses models
# (--model, --provider, --pin, --unpin, --reasoning-effort), as in the agents' own cron tool.


def _rule(words: str, help: str, *, flags: str = "", values: str = "", positionals: int | None = 0, check=None,
          handler=run_command, files: frozenset[str] = frozenset()) -> Rule:
    return Rule("hermes", ("cron", *words.split()), handler, everyone, options=frozenset(flags.split()),
                values=frozenset(values.split()), files=files, positionals=positionals, check=check, help=help)


def _incidents(caller: Caller, args: Args) -> None:
    if args.positionals[:1] == ("ack",):
        _change(caller, args)


def _notepad(caller: Caller, args: Args) -> None:
    if args.positionals[1:2] in (("set",), ("delete",)):
        _change(caller, args)


def rules() -> list[Rule]:
    create: dict[str, Any] = {"flags": "--no-agent --continuity --paused --wrap-response --no-wrap-response",
                              "files": _FILES, "values": f"{_SAVED} --paused-reason", "positionals": 2,
                              "check": _create, "handler": _run_saving}
    remove: dict[str, Any] = {"positionals": 1, "check": _not_managed, "handler": _run_removing}
    return [
        _rule("list", "List your schedules", flags="--all"),
        _rule("status", "Show whether schedules run"),
        _rule("doctor", "Check your schedules for problems"),
        _rule("runs", "Show past runs", values="--limit", positionals=1),
        _rule("history", "Show past runs", values="--limit", positionals=1),
        _rule("incidents", "List failures, or acknowledge one with: ack <ID>", values="--state", positionals=2,
              check=_incidents),
        _rule("notepad", "Read or write a schedule's notes", positionals=4, check=_notepad),
        _rule("create", f"Create a schedule, at least {MIN_MINUTES} minutes apart", **create),
        _rule("add", f"Create a schedule, at least {MIN_MINUTES} minutes apart", **create),
        _rule("edit", "Change a schedule", positionals=1, check=_edit, handler=_run_saving, files=_FILES,
              flags="--clear-skills --no-agent --agent --continuity --no-continuity --wrap-response --no-wrap-response "
                    "--inherit-wrap-response",
              values=f"{_SAVED} --schedule --prompt --add-skill --remove-skill"),
        _rule("pause", "Pause a schedule", positionals=1, check=_change),
        _rule("resume", "Resume a schedule", flags="--run-now", values="--at", positionals=1, check=_change),
        _rule("run", "Run a schedule now", positionals=1, check=_change, handler=_queue),
        _rule("cancel", "Stop a run", values="--reason", positionals=1, check=_change),
        _rule("remove", "Remove a schedule", **remove),
        _rule("rm", "Remove a schedule", **remove),
        _rule("delete", "Remove a schedule", **remove),
    ]


if __name__ == "__main__":
    raise SystemExit(main())
