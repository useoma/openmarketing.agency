"""The broker's rules for ``hermes_cli.oma_campaigns``.

A campaign agent works on its own campaign only: the campaign comes from its session, and another ID is refused. The
default agent names the campaign. Team leads read and message other campaigns where the command is made for that.

Not here: ``captcha`` (``captcha.py``), ``app-login`` (``logins.py``) and every command that runs a collector's or
watcher's code (``collectors.py``). ``oma_campaigns.sync`` and ``.standalone`` are for OMA itself and stay refused.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import json
from pathlib import Path
import re

from ..protocol import Caller, Event, FilePart, Refused, Request, Rule
from ..runner import run_command
from ..table import Args, agent_roles, everyone, find, roles

MODULE = ("--run-module", "hermes_cli.oma_campaigns")
Check = Callable[[Caller, Args], None]

DEFAULT = roles("default")
TEAM = roles("campaign")  # any agent of a campaign
AGENTS = roles("default", "campaign")
LEAD = agent_roles("orchestrator", default=True)
RESULTS = agent_roles("orchestrator", "analyst", default=True)
ANALYST = agent_roles("analyst")
PUBLISHER = agent_roles("publisher")

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PLAY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_TASK = re.compile(r"t_[0-9a-f]{8}")
_MAX_DEFINITION = 512 * 1024


# ---------------------------------------------------------------------------- one rule

def command(module: tuple[str, ...], name: str, allow: Callable[[Caller], bool], help: str, options: str = "",
            positionals: int | None = 0, *, handler=run_command, **more) -> Rule:
    """A rule for ``<module> <name>``. *options* lists its options; one that takes a value ends with ``=``."""
    listed = options.split()
    return Rule("hermes", (*module, *name.split()), handler, allow, help=help, positionals=positionals,
                options=frozenset(option.removesuffix("=") for option in listed),
                values=frozenset(option[:-1] for option in listed if option.endswith("=")), **more)


def _rule(name: str, *args, **more) -> Rule:
    return command(MODULE, name, *args, **more)


# ---------------------------------------------------------------------------- checks

def _at(args: Args, index: int) -> str | None:
    return args.positionals[index] if len(args.positionals) > index else None


def check_campaign(caller: Caller, named: str | None) -> None:
    if named is None:
        return
    own = caller.session.campaign_id
    if caller.session.role != "default" and named != own:
        raise Refused(f"You can only do this for your own campaign, {own}.")
    if not _SLUG.fullmatch(named):
        raise Refused("Give the campaign's ID, such as social-media.")


def _campaign(index: int = 0) -> Check:
    return lambda caller, args: check_campaign(caller, _at(args, index))


def _any_campaign(caller: Caller, args: Args) -> None:
    """Commands made to read or message another campaign still take nothing but an ID."""
    if (named := _at(args, 0)) is not None and not _SLUG.fullmatch(named):
        raise Refused("Give the campaign's ID, such as social-media. The campaigns command lists them.")


def _campaign_option(caller: Caller, args: Args) -> None:
    for named in args.values("--campaign"):
        check_campaign(caller, named)


def _campaign_left_out(caller: Caller, args: Args) -> None:
    """``spend``, ``launch-list`` and ``directory-list`` take an ID from the default agent alone."""
    check_campaign(caller, _at(args, 0))
    if caller.session.role == "campaign" and args.positionals:
        raise Refused("Leave out the campaign ID: this command always reads your own campaign.")


def _teammate(caller: Caller, args: Args) -> None:
    if (agent := _at(args, 0)) is None:
        return
    campaign, _, role = agent.partition("__")
    check_campaign(caller, campaign)
    if not _SLUG.fullmatch(role):
        raise Refused("Give the teammate's agent ID, such as social-media__writer.")


def check_task(task: str | None) -> None:
    if task is not None and not _TASK.fullmatch(task):
        raise Refused("Give the card's ID: t_ and 8 characters, such as t_1a2b3c4d.")


def _task(index: int) -> Check:
    return lambda caller, args: check_task(_at(args, index))


def _fenced(caller: Caller) -> bool:
    """OMA lets neither a card's worker nor a subagent write a board from a command (``runner._card``)."""
    return caller.subagent or caller.task_id is not None


def _writes_board(caller: Caller, args: Args) -> None:
    """Refused before anything is saved: the command itself would save first and fail at the board."""
    if _fenced(caller):
        raise Refused("This also changes a task board, which a card's work and a subagent can't do. Run it in the chat.")


def _sends_card(caller: Caller, args: Args) -> None:
    if caller.subagent:
        raise Refused("A message puts a card on a board, which a subagent can't do. Leave it to the agent that started you.")


def _all(*checks: Check) -> Check:
    def check(caller: Caller, args: Args) -> None:
        for each in checks:
            each(caller, args)
    return check


def _exactly(*choices: tuple[str, ...], options: dict[str, tuple[str, ...]] | None = None) -> Check:
    """The owner reads a sentence made from these arguments, so only complete and known ones get that far."""
    def check(caller: Caller, args: Args) -> None:
        if len(args.positionals) != 1 + len(choices):
            raise Refused(f"Give the campaign's ID{''.join(f', then {_either(names)}' for names in choices)}.")
        check_campaign(caller, args.positionals[0])
        for value, names in zip(args.positionals[1:], choices):
            if value not in names:
                raise Refused(f"Give {_either(names)}, not {value!r}.")
        for option, names in (options or {}).items():
            if any(value not in names for value in args.values(option)):
                raise Refused(f"{option} takes {_either(names)}.")
    return check


def _either(names: tuple[str, ...]) -> str:
    return " or ".join((", ".join(names[:-1]), names[-1])) if len(names) > 1 else names[0]


def _browser_state(caller: Caller, args: Args) -> None:
    if _at(args, 1) == "status":
        raise Refused("Only on and off work here, and both wait for the owner.")
    _exactly(("on", "off"))(caller, args)


def _reworded(caller: Caller, args: Args) -> None:
    """``--replace`` may stand alone (the JSON comes on stdin) or before its JSON, which then counts as an argument."""
    after = args[args.index("--replace") + 1:][:1] if args.has("--replace") else ()
    if len(args.positionals) > 2 and (not after or after[0].startswith("-")):
        raise Refused("Give the campaign and the post. A new text goes on stdin, and changed words after --replace.")


def _definition_named(index: int) -> Check:
    def check(caller: Caller, args: Args) -> None:
        if _at(args, index) == "-":
            raise Refused("Give the file's path: this command doesn't read stdin.")
    return check


def _brand_searches(caller: Caller, args: Args) -> None:
    """The check saves its answer in the brand folder, where the agent can put links."""
    for name in ("properties.json", "queries.json"):
        _no_links(caller.session.home, "oma", "brand", "research", "search", name)


def _no_links(home: Path, *parts: str) -> None:
    from hermes_cli.oma_workspace.paths import managed_path

    try:
        managed_path(home, *parts)
    except ValueError:
        raise Refused(f"{'/'.join(parts)} is or goes through a link. Put the real file there.") from None


# ---------------------------------------------------------------------------- commands that need a look at their input

def _create(caller: Caller, request: Request) -> Iterator[Event]:
    """``create`` opens two more places its definition names, one of them before it checks the definition: the
    play's folder (``play``, else ``id``) and each agent's folder (``agents``)."""
    path = find(request, caller)[1].args.positionals
    record = _record(request.files.get(path[0])) if path else {}
    for field, wanted in (("id", _SLUG), ("play", _PLAY)):
        value = record.get(field)
        if value is not None and not (isinstance(value, str) and wanted.fullmatch(value)):
            raise Refused(f"The definition's {field} must be an ID, such as social-media.", 1)
        if value:
            _no_links(caller.session.home, "oma", "plays", value, "play.yaml")
    agents = record.get("agents")
    for agent in agents if isinstance(agents, list) else ():
        campaign, _, role = agent.partition("__") if isinstance(agent, str) else ("", "", "")
        if campaign != record.get("id") or not _SLUG.fullmatch(role):
            raise Refused("Each of the definition's agents must be <campaign ID>__<role>.", 1)
        for name in ("SOUL.md", "config.yaml"):
            _no_links(caller.session.home, "oma", "agents", agent, name)
    _leaves_the_owners_choices(record)
    yield from run_command(caller, request)


def _leaves_the_owners_choices(record: dict) -> None:
    """A new campaign asks the owner first, as ``mode`` and ``replies`` do later, and its model and agents have the settings
    that ``records save-agents`` lets an agent set: never the model's address, which would get the owner's texts and key,
    or a costlier tier."""
    from .records import SETTINGS

    for field, asks in (("mode", ("approve", "control")), ("replies", ("approve",))):
        if field in record and record[field] not in asks:
            raise Refused(f"Nothing was created. Leave {field} out of the definition: a new campaign asks the owner first. "
                          f"If they want something else, run `{field}` for the campaign afterwards. It waits for their yes.", 1)
    closed = sorted(f"{section}.{key}" for section in ("model", "agent") if isinstance(record.get(section), dict)
                    for key in record[section] if (section, key) not in SETTINGS)
    if closed:
        raise Refused(f"Nothing was created. You can't set {', '.join(closed[:8])}. The owner decides this in the Console. "
                      "Leave it out of the definition.", 1)


def _record(part: FilePart | None) -> dict:
    """The definition as ``create`` will read it, or nothing when it can't: ``create`` then says why."""
    import hermes_yaml as yaml

    if part is None or part.data is None:
        return {}
    if len(part.data) > _MAX_DEFINITION:
        raise Refused("The definition is larger than 512 KiB.", 1)
    try:
        record = yaml.safe_load(part.data.decode("utf-8-sig"))
    except (yaml.YAMLError, ValueError, RecursionError):
        return {}
    return record if isinstance(record, dict) else {}


def _plan_save(caller: Caller, request: Request) -> Iterator[Event]:
    """A plan without its flow, and new first tasks, put cards on the board after the plan is saved. A team lead's own
    card may do that on its campaign's board (``oma_campaigns.__main__._own_board``). Where the board can't be written,
    that is refused before the save instead of after it."""
    if caller.subagent or (caller.task_id is not None and caller.session.role != "campaign"):
        _check_needs_no_card(caller, request)
    yield from run_command(caller, request)


def _check_needs_no_card(caller: Caller, request: Request) -> None:
    try:
        plan = json.loads(request.stdin)
    except (ValueError, RecursionError):
        return  # the command says what it expects
    if not isinstance(plan, dict):
        return
    saved = _saved_campaign(caller, _at(find(request, caller)[1].args, 0))
    if plan.get("kickoff") is not None and plan["kickoff"] != saved.get("kickoff"):
        raise Refused("Nothing was saved. New first tasks (kickoff) change cards on the board, which a card's work and a "
                      "subagent can't do. Leave out kickoff here.")
    changed = any(plan.get(key) is not None and plan[key] != saved.get(key, []) for key in ("goals", "plans"))
    if changed and plan.get("flow") is None and "flow" in saved:
        raise Refused("Nothing was saved. Changed goals or plans need their new flow in the same save.")


def _saved_campaign(caller: Caller, named: str | None) -> dict:
    from hermes_cli.oma_campaigns.install import _campaign_config_path, _campaigns_dir
    from hermes_cli.oma_campaigns.source import read_mapping
    from hermes_constants import get_default_hermes_root

    home = get_default_hermes_root(home=caller.session.home)
    try:
        return read_mapping(_campaign_config_path(_campaigns_dir(home), caller.session.campaign_id or named or ""))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------------------- what the owner reads before a click

_MODES = {"yolo": "Yolo: new drafts are approved and go out without anyone reviewing them",
          "approve": "Approve: you review each post before it goes out",
          "control": "Control: only posts you approve run, and scheduled work is paused"}
_MODE_OPTIONS = {
    "--replies": {"approve": "you approve each reply", "auto": "replies go out without asking you"},
    "--captcha-directories": {"skip": "directories with a CAPTCHA are left out",
                              "ask": "you are asked to clear a directory's CAPTCHA"},
    "--badge-directories": {"github": "OMA adds directory badges to your site through GitHub",
                            "owner": "you add directory badges to your site yourself",
                            "skip": "directories that want a badge are left out"},
    "--badge-limit": {str(most): f"your site gets at most {most} directory badge{'s' if most > 1 else ''}" for most in range(1, 51)},
}


def _mode_summary(caller: Caller, args: Args) -> str:
    campaign, mode = args.positionals
    also = "; ".join(words[args.value(option)] for option, words in _MODE_OPTIONS.items() if args.has(option))
    return f"Change the campaign {campaign} to {_MODES[mode]}." + (f" Also: {also}." if also else "")


def _replies_summary(caller: Caller, args: Args) -> str:
    campaign, value = args.positionals
    if value == "auto":
        return f"Let the campaign {campaign} send replies without asking you. Its posts still follow the campaign's mode."
    return f"Have the campaign {campaign} ask you before it sends a reply."


def _browser_summary(caller: Caller, args: Args) -> str:
    campaign, state = args.positionals
    if state == "on":
        return (f"Let the publisher of the campaign {campaign} browse with a copy of your Chrome profile, signed in to your "
                "own accounts.")
    return f"Stop the publisher of the campaign {campaign} from using your Chrome sign-ins, and delete its copy of them."


def _delete_summary(caller: Caller, args: Args) -> str:
    return (f"Delete the campaign {args.positionals[0]} for good: its agents, records, saved files, previews and draft. "
            "Its task board is archived.")


def summaries() -> dict[tuple[str, ...], Callable[[Caller, Args], str]]:
    return {(*MODULE, name): text for name, text in (
        ("delete", _delete_summary), ("mode", _mode_summary), ("replies", _replies_summary),
        ("directory-browser", _browser_summary))}


# ---------------------------------------------------------------------------- the rules

def rules() -> list[Rule]:
    return [*_setup(), *_owner(), *_reads(), *_team_lead(), *_results(), *_work(), *_directories()]


def _setup() -> list[Rule]:
    one = _campaign()
    return [
        _rule("list", DEFAULT, "List the campaigns"),
        _rule("status", DEFAULT, "Check a campaign's installation", positionals=1, check=one),
        _rule("configure", DEFAULT, "Fill in missing routing of an installed campaign", positionals=1, check=one),
        _rule("create", DEFAULT, "Create a paused campaign from a definition file", positionals=1, handler=_create,
              files=frozenset({"@0"}), check=_all(_writes_board, _definition_named(0))),
        _rule("install", DEFAULT, "Install a saved campaign definition", positionals=1, check=_all(_writes_board, one)),
        _rule("integrations", DEFAULT, "Suggest tools from the brand's record"),
        _rule("search-properties", DEFAULT, "Check which search properties cover the brand's hosts", positionals=None,
              check=_brand_searches),
        _rule("link-tools", DEFAULT, "Link the tools that are connected now", positionals=1,
              check=_all(_writes_board, one)),
        _rule("refresh-skills", DEFAULT, "Bring the roles' OMA skills up to date", positionals=1, check=one),
        _rule("validate", everyone, "Check a record file without saving it", positionals=2, files=frozenset({"@1"}),
              check=_definition_named(1)),
    ]


def _owner() -> list[Rule]:
    """What the owner asks for in the chat, and the four actions that wait for their click."""
    one, turn = _campaign(), {"owner_turn": True}
    post = [_rule(f"post {name}", DEFAULT, help, options, positionals, check=check, **turn)
            for name, help, options, positionals, check in (
                ("show", "Read one post", "", 2, None),
                ("move", "Give a post another time", "--to=", 2, None),
                ("cancel", "Stop a post before it goes out", "--reason= --remake", 2, None),
                ("restore", "Put back a cancelled post", "", 2, None),
                ("undo-approval", "Take the owner's OK back", "", 2, None),
                ("edit", "Change a draft's words", "--title= --replace --to=", 3, _reworded),
                ("ask", "Show the owner a post with a button", "", 3, None))]
    return [
        _rule("answer", DEFAULT, "Save the owner's answer to a card's question", positionals=3,
              check=_all(one, _task(1)), **turn),
        _rule("posts", DEFAULT, "List the open and stopped posts", positionals=1, **turn),
        *post,
        _rule("task", DEFAULT, "Dismiss a task, mark it done or stop its work", positionals=3,
              check=_all(_campaign(1), _task(2)), **turn),
        _rule("show brand", DEFAULT, "Read the brand", **turn),
        _rule("show campaign", DEFAULT, "Read a campaign's name, description, goals and plan", positionals=1, **turn),
        _rule("change brand", DEFAULT, "Change the brand", positionals=1, **turn),
        _rule("change campaign", DEFAULT, "Change a campaign's name, description, goals or plan", "--reason=", 2, **turn),
        _rule("lifecycle", DEFAULT, "Pause or resume a campaign", positionals=2, check=one, **turn),
        _rule("captcha-directories", DEFAULT, "Skip directories with a CAPTCHA, or ask the owner", positionals=2,
              check=one, **turn),
        _rule("badge-directories", DEFAULT, "Choose how directory badges get on the site", positionals=2, check=one,
              **turn),
        _rule("directory-imap", DEFAULT, "Save the mailbox the owner gave for listings", positionals=1, **turn),
        _rule("directory-saas-page-key", DEFAULT, "Save the SaaS Page key the owner gave", positionals=1, **turn),
        _rule("delete", DEFAULT, "Delete a paused campaign", positionals=1, check=_all(_writes_board, _exactly()),
              approval=True),
        _rule("mode", DEFAULT, "Change a stopped campaign's mode", " ".join(f"{name}=" for name in _MODE_OPTIONS), 2,
              check=_all(_writes_board, _exactly(tuple(_MODES), options={
                  name: tuple(words) for name, words in _MODE_OPTIONS.items()})), approval=True),
        _rule("replies", DEFAULT, "Send replies with or without the owner's OK", positionals=2,
              check=_exactly(("approve", "auto")), approval=True),
        _rule("directory-browser", DEFAULT, "Let the publisher use the owner's Chrome sign-ins", positionals=2,
              check=_browser_state, approval=True),
    ]


def _reads() -> list[Rule]:
    return [
        _rule("overview", DEFAULT, "See every campaign at a glance"),
        _rule("waiting", DEFAULT, "See what a campaign waits for from its owner", positionals=1, check=_campaign()),
        _rule("campaigns", LEAD, "List the campaigns and their goals"),
        _rule("campaign-state", LEAD, "See what any campaign's team does", positionals=1, check=_any_campaign),
        _rule("campaign-learnings", LEAD, "Read any campaign's learnings", positionals=1, check=_any_campaign),
        _rule("messages", LEAD, "Read your messages with other campaigns", "--open"),
        _rule("message", LEAD, "Message another campaign's team lead", "--kind= --title=", 1,
              check=_all(_sends_card, _any_campaign)),
        _rule("message-reply", agent_roles("orchestrator"), "Answer a question from another campaign", positionals=1,
              check=_all(_sends_card, _task(0))),
        _rule("workspace-tools", AGENTS, "See tools connected elsewhere in this workspace", "--tool=", 1,
              check=_campaign()),
        _rule("quota", AGENTS, "See how much paced work is free", "--deliverable=", 1, check=_campaign()),
        _rule("spend", AGENTS, "Read what paid tool calls cost", "--tool=", 1, check=_campaign_left_out),
    ]


def _team_lead() -> list[Rule]:
    one, planned = _campaign(), _campaign_option
    return [
        _rule("plan-tools", LEAD, "Read the tools, goals and plan", positionals=1, check=one),
        _rule("plan-save", LEAD, "Save the goals, plan and flow", "--reviewed= --revision= --reason= --results-through=", 1,
              handler=_plan_save, check=one),
        _rule("skips", LEAD, "Read which drafts the owner skipped, and why", "--since=", 1, check=one),
        _rule("instructions", LEAD, "Read the owner's instructions", positionals=1, check=one),
        _rule("soul-save", LEAD, "Save a teammate's SOUL", "--version= --revision=", 1, check=_teammate),
        _rule("instructions-applied", LEAD, "Record that the owner's instructions are applied", "--version= --summary=", 1,
              check=one),
        _rule("planned-posts", LEAD, "Read the planned posts", "--campaign=", check=planned),
        _rule("planned-posts-add", LEAD, "Plan posts", "--revision= --campaign=", check=planned),
        _rule("planned-posts-update", LEAD, "Change a planned post", "--version= --campaign=", 1, check=planned),
        _rule("planned-posts-remove", LEAD, "Take a planned post off the calendar", "--version= --reason= --campaign=", 1,
              check=planned),
        # These only read or change a watcher's record. Saving, testing and running its code is in collectors.py.
        _rule("activity-watchers", LEAD, "List the activity watchers", positionals=1, check=one),
        _rule("activity-watcher-skip", LEAD, "Record that a tool has nothing to watch", "--reason=", 2, check=one),
        _rule("activity-watcher-wait", LEAD, "Record that a tool is out until a time", "--until= --reason=", 2, check=one),
        _rule("activity-watcher-remove", LEAD, "Remove a tool's activity watcher", positionals=2, check=one),
    ]


def _plan_author(caller: Caller, args: Args) -> None:
    check_campaign(caller, _at(args, 0))
    if caller.session.role == "default":  # its plan queues the analyst's cards; the analyst's own plan queues none
        _writes_board(caller, args)


def _results() -> list[Rule]:
    one = _campaign()
    return [
        _rule("analytics-status", RESULTS, "Read whether the results are fresh", positionals=1, check=one),
        _rule("analytics-read", RESULTS, "Read saved results", "--source= --account= --metric= --start= --end= "
              "--breakdown= --before= --limit=", 1, check=one),
        _rule("analytics-breakdown", RESULTS, "Read a saved breakdown", "--metric= --before= --limit=", 3, check=one),
        _rule("analytics-plan", RESULTS, "Read what is measured", positionals=1, check=one),
        _rule("analytics-collectors", RESULTS, "List the collectors and their tests", positionals=1, check=one),
        _rule("analytics-plan-save", agent_roles("analyst", default=True), "Save what is measured", positionals=1,
              check=_plan_author),
        _rule("analytics-plan-gap", ANALYST, "Record that a measure can't be read", "--reason=", 2, check=one),
        _rule("analytics-save", ANALYST, "Save results", positionals=1, check=one),
    ]


def _work() -> list[Rule]:
    return [
        _rule("play-numbers-save", TEAM, "Save the numbers your play made"),
        _rule("work-save", TEAM, "Save your work for a Results section", positionals=2, check=_campaign()),
        _rule("spend-record", TEAM, "Record a paid tool call", "--key= --note=", 2),
    ]


def _directories() -> list[Rule]:
    from .publications import publication

    return [
        _rule("directories", everyone, "Find directories", "--niche= --automated --include-social-sign-in --min-dr= "
              "--limit=", 1),
        _rule("directory-add", AGENTS, "Add a directory that isn't in the catalog",
              "--name= --submit-url= --notes= --dr= --cost=", 1),
        _rule("launches", everyone, "List the product launch boards", "--no-person"),
        _rule("launch-list", AGENTS, "List a campaign's launches", positionals=1, check=_campaign_left_out),
        _rule("directory-list", AGENTS, "List a campaign's directory listings", positionals=1, check=_campaign_left_out),
        _rule("directory-existing", TEAM, "Record where the product is already listed",
              "--listed= --url= --inbox= --outcome= --reason= --detail= --place= --links=", None, files=frozenset({"--links"})),
        _rule("directory-desk", TEAM, "Save a finished search for more directories", "--way= --query= --added=", 1),
        _rule("directory-submit", PUBLISHER, "Send an approved listing", positionals=2, check=publication),
        _rule("directory-status", TEAM, "Read how a listing goes", positionals=1, check=publication),
        _rule("launch-submit", PUBLISHER, "Book an approved launch", positionals=2, check=publication),
        _rule("launch-status", TEAM, "Read how a launch goes", positionals=1, check=publication),
        _rule("directory-account", PUBLISHER, "Get OMA's own account for a directory",
              "--mark= --sign-in-page=", 2, secret_output=True),
        _rule("directory-inbox", PUBLISHER, "Read a directory's confirmation link or code", "--since=", 2,
              secret_output=True),
        _rule("launch-saas-page-key", PUBLISHER, "Save the SaaS Page key you created", "--check", 1),
    ]
