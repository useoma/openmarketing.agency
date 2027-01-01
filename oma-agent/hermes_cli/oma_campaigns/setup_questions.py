"""The questions a play asks its owner when they set a campaign up, their answers, and what those do to its tools.

A play lists its ``questions``, each with options to pick from. An option names the tools it stands for, so an answer
decides about every tool its question names: the picked ones are part of the campaign and the others are not. A question
left open changes nothing. An option can also ``install`` one of OMA's own apps, which the Console does once the owner
picked it, and say how often ``jobs`` of the play run (``oma_workspace.schedules.follow_setup_answers``). The answers
are saved beside the campaign in ``setup-answers.json``, which only the Workspace API writes.

The campaign's plan can be written before, while or after the owner answers, so markers beside the answers say which of
them were used: ``applied`` by the campaign's tools, ``planned`` by its plan, ``scheduled`` by its jobs. Each holds the
digest of those answers (``scheduled`` of the paces they name), so newer answers are never taken for used ones.
"""

from collections.abc import Iterable, Mapping
from hashlib import sha256
import json
from pathlib import Path
import re

from hermes_cli.oma_campaigns import tool_groups
from hermes_cli.oma_campaigns.connection_state import (
    CONNECTIONS, CONNECTORS, IDENTIFIER, matches, pack_bindings, saved_bindings, selected_ids,
)
from hermes_cli.oma_campaigns.integrations import canonical_integration_id, hosted_only, hosts_apps, integration_catalog
from hermes_cli.oma_campaigns.kickoff import play_field, play_groups
from hermes_cli.oma_campaigns.source import _member, read_mapping
from utils import atomic_write_text

FIELD = "questions"
FILE = "setup-answers.json"
MARKERS = {"applied": ".setup-answers-applied", "planned": ".setup-answers-planned", "scheduled": ".setup-answers-scheduled"}
CLOSED = ".setup-answers-closed"  # the campaign started once, so its questions are not asked any more
MAX_QUESTIONS, MAX_OPTIONS, MAX_ASK, MAX_LABEL = 6, 8, 100, 30
_QUESTION_KEYS = {"id", "ask", "multiple", "after", "only", "options"}
_OPTION_KEYS = {"id", "label", "tools", "optional", "alone", "install", "jobs"}
_CADENCE = re.compile(r"daily|weekly|[1-7]/week")

Answers = dict[str, list[str]]


# --- The play's questions -------------------------------------------------------------------------------------------


def _option_problems(where: str, option: object, seen: set[str]) -> list[str]:
    if not isinstance(option, Mapping):
        return [f"{where}: must be a mapping {{id, label, tools, optional, alone, install, jobs}}"]
    found = [f"{where}: unknown field {key!r}" for key in option if key not in _OPTION_KEYS]
    ident, label, tools = option.get("id"), option.get("label"), option.get("tools", [])
    if not isinstance(ident, str) or not matches(IDENTIFIER, ident) or ident in seen:
        found.append(f"{where}: id must be a lowercase, hyphen-separated slug that no other option of the question has")
    else:
        seen.add(ident)
    if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL:
        found.append(f"{where}: label must be a short text of at most {MAX_LABEL} characters")
    if not isinstance(tools, list) or any(
            not isinstance(tool, str) or canonical_integration_id(tool) not in integration_catalog() for tool in tools):
        found.append(f"{where}: tools must list IDs of the integration catalog")
    found += [f"{where}: {key} must be true or false" for key in ("optional", "alone")
              if key in option and not isinstance(option[key], bool)]
    if "install" in option and (option["install"] not in sorted(CONNECTORS) or option["install"] not in (tools or ())):
        found.append(f"{where}: install must be one of the option's tools that is an app of OMA ({', '.join(sorted(CONNECTORS))})")
    if option.get("optional") and not tools:
        found.append(f"{where}: optional is about the option's tools, and it has none")
    jobs = option.get("jobs", {})
    if not isinstance(jobs, Mapping) or any(not matches(IDENTIFIER, job) or not matches(_CADENCE, cadence)
                                            for job, cadence in jobs.items()):
        found.append(f"{where}: jobs must map jobs of the play to daily, weekly or N/week")
    return found


def _earlier(question: Mapping) -> list:
    """The questions that this one comes ``after``: one ID, or a list of them."""
    after = question.get("after", [])
    return after if isinstance(after, list) else [after]


def problems(value: object) -> list[str]:
    """What is wrong with a play's authored questions."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_QUESTIONS:
        return [f"{FIELD} must be a list of 1 to {MAX_QUESTIONS} questions"]
    found, ids = [], set()
    offered: dict[str, set] = {}  # the option ids of each question so far
    paced: set[str] = set()  # the jobs whose pace a question so far decides
    for index, question in enumerate(value):
        where = f"{FIELD}[{index}]"
        if not isinstance(question, Mapping):
            found.append(f"{where}: must be a mapping {{id, ask, multiple, after, only, options}}")
            continue
        found += [f"{where}: unknown field {key!r}" for key in question if key not in _QUESTION_KEYS]
        ident, ask, options = question.get("id"), question.get("ask"), question.get("options")
        earlier = [item for item in _earlier(question) if isinstance(item, str) and item in ids]
        if "after" in question and (not earlier or len(earlier) < len(_earlier(question))):
            found.append(f"{where}: after must be the id of an earlier question, or a list of them")
        only = question.get("only")
        if "only" in question and (not isinstance(only, list) or not only or any(
                not isinstance(item, str) or not any(item in offered.get(first, ()) for first in earlier) for item in only)):
            found.append(f"{where}: only must list options of the question it comes after")
        if not matches(IDENTIFIER, ident) or ident in ids:
            found.append(f"{where}: id must be a lowercase, hyphen-separated slug that no other question has")
        else:
            ids.add(ident)
        if not isinstance(ask, str) or not ask.strip() or len(ask) > MAX_ASK:
            found.append(f"{where}: ask must be a question of at most {MAX_ASK} characters")
        if "multiple" in question and not isinstance(question["multiple"], bool):
            found.append(f"{where}: multiple must be true or false")
        if not isinstance(options, list) or not 2 <= len(options) <= MAX_OPTIONS:
            found.append(f"{where}: options must list 2 to {MAX_OPTIONS} options")
            continue
        seen: set[str] = set()
        for number, option in enumerate(options):
            found += _option_problems(f"{where} options[{number}]", option, seen)
        offered[str(ident)] = seen
        named = [job for option in options if isinstance(option, Mapping) and isinstance(option.get("jobs"), Mapping)
                 for job in option["jobs"]]
        if paced & set(named) or (question.get("multiple") and len(set(named)) < len(named)):
            found.append(f"{where}: only one answer can decide how often a job runs")
        paced.update(named)
    return found


def play_questions(home: Path, config: dict) -> list[dict]:
    """The questions of the campaign's play, with canonical tool IDs. Ones that are out of order are not asked."""
    authored = play_field(home, config, FIELD)
    if not isinstance(authored, list) or problems(authored):
        return []
    found = [{"id": question["id"], "ask": " ".join(question["ask"].split()), "multiple": question.get("multiple", False),
             **{key: question[key] for key in ("after", "only") if key in question},
             "options": [{"id": option["id"], "label": " ".join(option["label"].split()),
                          "tools": [canonical_integration_id(tool) for tool in option.get("tools", [])],
                          "optional": option.get("optional", False), "alone": option.get("alone", False),
                          **{key: option[key] for key in ("install", "jobs") if key in option}}
                         for option in question["options"]]} for question in authored]
    return found if hosts_apps() else _without_hosting(found)


def _without_hosting(questions: list[dict]) -> list[dict]:
    """The questions on the owner's own computer (OMA Desktop), where OMA can't host an app: no answer installs or brings
    one, and a question with one answer left isn't asked."""
    kept: list[dict] = []
    for question in questions:
        options = [{**option, "tools": [tool for tool in option["tools"] if not hosted_only(integration_catalog()[tool])]}
                   for option in question["options"] if "install" not in option]
        if len(options) > 1 and ("after" not in question or any(item["id"] in _earlier(question) for item in kept)):
            kept.append({**question, "options": options})
    return kept


# --- The owner's answers --------------------------------------------------------------------------------------------


def _picked(question: dict, answers: Mapping) -> list[dict]:
    chosen = answers.get(question["id"], ())
    return [option for option in question["options"] if option["id"] in chosen]


def _asked(question: dict, questions: list[dict], answers: Mapping) -> bool:
    """A question that comes ``after`` others is asked once an answer to one of them brings a tool, or is one of ``only``."""
    earlier = [item for item in questions if item["id"] in _earlier(question)]
    return not earlier or any(option["id"] in question["only"] if "only" in question else option["tools"]
                              for first in earlier for option in _picked(first, answers))


def installs(home: Path, config: dict) -> set[str]:
    """The apps of OMA that the owner asked to install for this campaign."""
    answers = saved(home, config) or {}
    return {option["install"] for question in play_questions(home, config) for option in _picked(question, answers)
            if "install" in option}


def cadences(home: Path, config: dict) -> dict[str, str]:
    """How often the jobs run whose pace a question decides, by job ID: as the owner answered, or as the play has it
    while that question is open."""
    answers, found = saved(home, config) or {}, {}
    jobs = play_field(home, config, "jobs")
    own = {job.get("id"): job.get("cadence") for job in (jobs if isinstance(jobs, list) else []) if isinstance(job, Mapping)}
    for question in play_questions(home, config):
        picked = _picked(question, answers)
        for option in picked or question["options"]:
            for job, cadence in option.get("jobs", {}).items():
                if picked or matches(_CADENCE, own.get(job)):
                    found[job] = cadence if picked else own[job]
    return found


def checked(questions: list[dict], answers: object) -> Answers:
    """The owner's answers in the order of the questions, without the open ones and those not asked after all."""
    known = {question["id"]: {option["id"] for option in question["options"]} for question in questions}
    if not isinstance(answers, Mapping) or any(
            key not in known or not isinstance(chosen, list) or any(not isinstance(item, str) for item in chosen)
            or not set(chosen) <= known[key] for key, chosen in answers.items()):
        raise ValueError("These questions changed. Reload the page and answer them again.")
    found: Answers = {}
    for question in questions:
        picked = _picked(question, answers)
        if len(picked) > 1 and (not question["multiple"] or any(option["alone"] for option in picked)):
            raise ValueError(f"Pick one answer to “{question['ask']}”")
        if picked and _asked(question, questions, found):
            found[question["id"]] = [option["id"] for option in picked]
    return found


def _folder(home: Path, campaign_id: str) -> Path:
    path = home
    for name in ("oma", "campaigns", campaign_id):
        path = _member(path, name)
    return path


def _read(path: Path) -> str:
    try:
        return _member(path.parent, path.name).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""


def _digest(answers: Answers | dict[str, str]) -> str:
    return sha256(json.dumps(answers, sort_keys=True).encode()).hexdigest()


def saved(home: Path, config: dict) -> Answers | None:
    """The saved answers that its play still asks for, or None when the owner has not gone through the questions."""
    try:
        answers = json.loads(_read(_folder(home, str(config.get("id"))) / FILE) or "null")
    except ValueError:
        return None
    if not isinstance(answers, dict):
        return None
    questions = play_questions(home, config)
    try:
        # A play that changed since keeps the answers to what it still asks.
        return checked(questions, {
            question["id"]: [option["id"] for option in _picked(question, answers)]
            for question in questions if isinstance(answers.get(question["id"]), list)})
    except ValueError:
        return {}


def save(home: Path, campaign_id: str, answers: Answers) -> None:
    atomic_write_text(_folder(home, campaign_id) / FILE, json.dumps(answers, indent=2) + "\n")


def unused(home: Path, config: dict, marker: str) -> Answers:
    """The answers that the campaign's tools (``applied``) or its plan (``planned``) don't follow yet."""
    answers = saved(home, config) or {}
    return answers if answers and _marked(home, config, marker) != _digest(answers) else {}


def unscheduled(home: Path, config: dict) -> dict[str, str]:
    """The ``cadences`` that the campaign's jobs don't follow yet, until it first starts. An answer about something else
    changes none of them."""
    paces = cadences(home, config) if is_open(home, config) else {}
    return paces if paces and _marked(home, config, "scheduled") != _digest(paces) else {}


def withdrawn(home: Path, config: dict) -> bool:
    """Whether the owner took back every answer that the plan was told about."""
    return saved(home, config) == {} and _marked(home, config, "planned") not in ("", _digest({}))


def _marked(home: Path, config: dict, marker: str) -> str:
    return _read(_folder(home, str(config.get("id"))) / MARKERS[marker]).strip()


def mark(home: Path, campaign_id: str, marker: str, answers: Answers | dict[str, str]) -> None:
    atomic_write_text(_folder(home, campaign_id) / MARKERS[marker], _digest(answers) + "\n")


def close(home: Path, config: dict) -> None:
    """The campaign starts, so from now on its tools and instructions are what the owner changes, also while it is paused."""
    if play_questions(home, config):
        atomic_write_text(_folder(home, str(config.get("id"))) / CLOSED, "")


def is_open(home: Path, config: dict) -> bool:
    """Whether the owner can still answer: until the campaign first starts."""
    return not (config.get("kickoff_queued_at") or config.get("lifecycle_state") == "resumed"
                or (_folder(home, str(config.get("id"))) / CLOSED).exists())


def described(home: Path, config: dict, answers: Answers) -> list[dict]:
    """The answers in words: each question with what the owner picked, and what OMA does about it itself."""
    found = []
    for question in play_questions(home, config):
        if question["id"] not in answers:
            continue
        picked = _picked(question, answers)
        apps = " and ".join(integration_catalog()[option["install"]]["name"] for option in picked if "install" in option)
        found.append({"question": question["ask"], "answer": ", ".join(option["label"] for option in picked),
                      **({"note": f"OMA installs {apps} on the owner's server and connects it to this campaign itself. Plan with "
                                  "it, without a step or a request to install or connect it."} if apps else {})})
    return found


def as_lines(described_answers: Iterable[dict]) -> str:
    return "\n".join(f"- {item['question']} {item['answer']}" + (f" ({item['note']})" if "note" in item else "")
                     for item in described_answers)


# --- What the answers do to the campaign's tools --------------------------------------------------------------------


def _own_group(record: dict, question: dict, tool: str) -> None:
    """Make *tool* optional: a group of its own that nobody has to connect."""
    raw = [dict(group) for group in record.get(tool_groups.FIELD) or [] if isinstance(group, Mapping)]
    raw.append({"id": f"{question['id']}-{tool}"[:64].rstrip("-"), "name": integration_catalog()[tool]["name"],
                "needed": "none", "integrations": [tool]})
    record[tool_groups.FIELD] = raw


def _leave_own_group(record: dict, questions: list[dict], tool: str) -> None:
    """Undo ``_own_group`` for a tool that the owner now says they use."""
    own = {f"{question['id']}-{tool}"[:64].rstrip("-") for question in questions}
    raw = record.get(tool_groups.FIELD)
    if isinstance(raw, list):
        kept = [group for group in raw if not (isinstance(group, Mapping) and group.get("id") in own)]
        if kept:
            record[tool_groups.FIELD] = kept
        else:
            del record[tool_groups.FIELD]


def apply(home: Path, record: dict, answers: Answers) -> None:
    """Change the record's tools, their groups and their connections to what the owner answered."""
    questions = play_questions(home, record)
    named: set[str] = set()
    wanted: dict[str, dict | None] = {}  # each picked tool, with the question that leaves it optional
    for question in questions:
        picked = _picked(question, answers)
        if not picked:
            continue
        named.update(tool for option in question["options"] for tool in option["tools"])
        for option in picked:
            for tool in option["tools"]:
                if not option["optional"]:
                    wanted[tool] = None
                else:
                    wanted.setdefault(tool, question)
    if not named:
        return
    before = selected_ids(record)
    offered = play_groups(home, record)
    kept = [tool for tool in before if tool not in named or tool in wanted]
    tool_groups.reselect(record, [*kept, *(tool for tool in wanted if tool not in kept)], offered)
    for tool, optional_for in wanted.items():
        tool_groups.rejoin(record, tool, offered)
        if optional_for is None:
            _leave_own_group(record, questions, tool)
        elif tool not in tool_groups.members(record):
            _own_group(record, optional_for, tool)
    tool_groups.require(record, [tool for tool, optional_for in wanted.items() if optional_for is None], offered)
    if CONNECTIONS in record:
        now = set(selected_ids(record))
        record[CONNECTIONS] = pack_bindings({key: value for key, value in saved_bindings(record).items() if key in now})


# --- What the Console shows -----------------------------------------------------------------------------------------


def _observed(home: Path) -> set[str]:
    """The tools the brand's own public pages show it uses."""
    try:
        record = read_mapping(_member(_member(_member(home, "oma"), "brand"), "config.yaml"))
    except (OSError, ValueError):
        return set()
    integrations, channels = record.get("integrations"), record.get("channels")
    social = channels.get("social") if isinstance(channels, dict) else None
    found = {key for key, row in (integrations if isinstance(integrations, dict) else {}).items()
             if isinstance(row, dict) and row.get("status") == "observed"}
    found |= {str(row.get("platform")) for row in (social if isinstance(social, list) else [])
              if isinstance(row, dict) and row.get("status") == "verified"}
    return {canonical_integration_id(key.replace("_", "-")) for key in found}


def _suggested(question: dict, observed: set[str]) -> list[str]:
    """The options the brand research already answers; the first one where only one can be picked. Never one that installs
    an app, or one that can be paid from their Composio balance without an account of its own (``instant``): that takes
    the owner's own yes."""
    found = [option["id"] for option in question["options"]
             if option["tools"] and "install" not in option and set(option["tools"]) <= observed
             and not any(integration_catalog()[tool].get("instant") for tool in option["tools"])]
    return found if question["multiple"] else found[:1]


def projection(home: Path, config: dict) -> dict:
    """The questions for the setup screen with the owner's answers, or what the research suggests before they answer."""
    questions = play_questions(home, config)
    if not questions:
        return {}
    answers, observed = saved(home, config), _observed(home)
    return {"questions": [
        {**{key: question[key] for key in ("id", "ask", "multiple", "after", "only") if key in question},
         "suggested": _suggested(question, observed),
         "options": [{"id": option["id"], "label": option["label"], "alone": option["alone"], "tool": bool(option["tools"]),
                      **({"install": option["install"]} if "install" in option else {})}
                     for option in question["options"]]} for question in questions],
        **({"answers": answers} if answers is not None else {})}
