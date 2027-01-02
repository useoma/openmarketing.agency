"""The broker's rules for campaign and publication commands: who may run each one, on which campaign, with what."""

import argparse
import json
import sys
from types import SimpleNamespace

import pytest

from hermes_cli.oma_broker import table
from hermes_cli.oma_broker.commands import campaigns, publications
from hermes_cli.oma_broker.protocol import Caller, Exit, FilePart, Need, Output, Request, Session

CAMPAIGNS, PUBLICATIONS, MEDIA = campaigns.MODULE, publications.PUBLICATIONS, publications.MEDIA
POST, CARD = "ab" * 16, "t_1a2b3c4d"
# Subcommands of ``hermes_cli.oma_campaigns`` whose rules are in another module of ``commands/``.
ELSEWHERE = {
    "captcha": "captcha.py", "app-login list": "logins.py", "app-login checked": "logins.py", "app-login run": "logins.py",
    **dict.fromkeys(("analytics-collector-save", "analytics-collector-test", "analytics-collect", "analytics-refresh",
                     "activity-watcher-save", "activity-watcher-test", "activity-check"), "collectors.py"),
}
RULES = (*campaigns.rules(), *publications.rules())


@pytest.fixture(autouse=True)
def ran(monkeypatch):
    """The commands that got through every check, instead of the real ``hermes``."""
    done = []

    def run_command(caller, request):
        done.append(request)
        yield Output("stdout", b"done")
        yield Exit(0)

    monkeypatch.setattr(campaigns, "run_command", run_command)
    # ``command`` took the real one as its default when the module was loaded.
    monkeypatch.setitem(campaigns.command.__kwdefaults__, "handler", run_command)
    rules = (*campaigns.rules(), *publications.rules())
    monkeypatch.setattr(table, "all_rules", lambda: rules)
    monkeypatch.setattr(table, "_summaries", campaigns.summaries)
    log = SimpleNamespace(log=lambda *_, **__: None)
    monkeypatch.setitem(sys.modules, "hermes_cli.oma_broker.audit", log)
    monkeypatch.setattr("hermes_cli.oma_broker.audit", log, raising=False)
    return done


@pytest.fixture
def asked(monkeypatch):
    found = []
    approvals = SimpleNamespace(ask=lambda caller, rule, request, summary: (
        found.append(summary), SimpleNamespace(id="a1"))[1])
    monkeypatch.setitem(sys.modules, "hermes_cli.oma_broker.approvals", approvals)
    monkeypatch.setattr("hermes_cli.oma_broker.approvals", approvals, raising=False)
    return found


@pytest.fixture
def who(tmp_path):
    def make(role="default", turn=None, **extra):
        campaign = role not in ("default", "maintenance")
        name = f"spring__{role}" if campaign else role
        home = tmp_path if role == "default" else tmp_path / "profiles" / name
        session = Session("s1", name, home, "campaign" if campaign else role, "spring" if campaign else None,
                          role if campaign else None, "chat1")
        return Caller(session, turn or ("task" if campaign else "owner"), "p1", **extra)
    return make


def answer(caller, module, *argv, stdin=b"", files=None):
    *events, end = table.run(caller, Request("hermes", (*module, *argv), "/work", stdin, files or {}))
    return end, b"".join(event.data for event in events if isinstance(event, Output)).decode()


def refused(caller, module, *argv, **extra):
    end, text = answer(caller, module, *argv, **extra)
    assert isinstance(end, Exit) and end.code in (1, 2), (end, text)
    return text


def allowed(caller, module, *argv, **extra):
    end, text = answer(caller, module, *argv, **extra)
    assert end == Exit(0), text


# ---------------------------------------------------------------------------- the list follows the real parsers

def leaves(parser, words=()):
    """Each subcommand of a parser, with its last parser."""
    nested = next((action for action in parser._actions if isinstance(action, argparse._SubParsersAction)), None)
    if nested is None:
        yield " ".join(words), parser
        return
    for name, sub in nested.choices.items():
        yield from leaves(sub, (*words, name))


@pytest.fixture
def real(monkeypatch):
    from hermes_cli.oma_campaigns import __main__ as main, draft_edits, media, owner_timezone, publications as posts

    class Built(Exception):
        pass

    def stop(parser, *_args, **_kwargs):
        raise Built(parser)

    found = {}
    with monkeypatch.context() as patched:
        patched.setattr(argparse.ArgumentParser, "parse_args", stop)
        for words, module in ((CAMPAIGNS, main), (PUBLICATIONS, posts), (MEDIA, media),
                              (publications.DRAFT_EDITS, draft_edits), (publications.OWNER_TIMEZONE, owner_timezone)):
            with pytest.raises(Built) as built:
                module.main([])
            found |= {(*words, *name.split()): parser for name, parser in leaves(built.value.args[0])}
    return found


def test_every_subcommand_has_a_rule_here_or_in_a_named_module(real):
    elsewhere = {(*CAMPAIGNS, *name.split()) for name in ELSEWHERE}
    ours = {rule.words for rule in RULES}
    assert set(real) - ours == elsewhere
    assert ours <= set(real)
    assert len(ours) == len(RULES)


def test_options_and_arguments_are_the_real_ones(real):
    for rule in RULES:
        options, values, count = set(), set(), 0
        for action in real[rule.words]._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if action.option_strings:
                options.update(action.option_strings)
                if action.nargs != 0:
                    values.update(action.option_strings)
            else:
                count = None if count is None or action.nargs in ("*", "+", argparse.REMAINDER) else count + 1
        if rule.words[-2:] == ("post", "edit"):
            # ``--replace`` may stand alone, so its value counts as one more argument.
            values, count = values - {"--replace"}, count + 1
        assert (rule.options, rule.values, rule.positionals) == (options, values, count), rule.words


# ---------------------------------------------------------------------------- roles and campaigns

@pytest.mark.parametrize("role, module, argv", [
    ("default", CAMPAIGNS, ("list",)),
    ("default", CAMPAIGNS, ("status", "autumn")),
    ("default", CAMPAIGNS, ("plan-tools", "autumn")),
    ("default", CAMPAIGNS, ("analytics-read", "autumn", "--source", "ga4", "--limit=5")),
    ("default", CAMPAIGNS, ("spend", "autumn", "--tool", "A", "--tool", "B")),
    ("default", CAMPAIGNS, ("search-properties", "example.com", "docs.example.com")),
    ("default", CAMPAIGNS, ("planned-posts", "--campaign", "autumn")),
    ("default", publications.OWNER_TIMEZONE, ()),
    ("orchestrator", CAMPAIGNS, ("plan-tools",)),
    ("orchestrator", CAMPAIGNS, ("analytics-status", "spring")),
    ("orchestrator", CAMPAIGNS, ("campaign-state", "autumn")),
    ("orchestrator", CAMPAIGNS, ("campaign-learnings", "autumn")),
    ("orchestrator", CAMPAIGNS, ("message", "autumn", "--kind", "ask", "--title", "Hi")),
    ("orchestrator", CAMPAIGNS, ("message-reply", CARD)),
    ("orchestrator", CAMPAIGNS, ("soul-save", "spring__writer", "--version", "1", "--revision", "r")),
    ("orchestrator", CAMPAIGNS, ("activity-watcher-skip", "spring", "github", "--reason", "none")),
    ("analyst", CAMPAIGNS, ("analytics-save", "spring")),
    ("analyst", CAMPAIGNS, ("analytics-plan-save", "spring")),
    ("publisher", CAMPAIGNS, ("directory-submit", POST, "2")),
    ("publisher", CAMPAIGNS, ("directory-account", "toolhub", "me@example.com", "--mark", "reset")),
    ("publisher", CAMPAIGNS, ("directory-account", "toolhub", "me@example.com", "--sign-in-page", "https://id.toolhub.example/")),
    ("publisher", PUBLICATIONS, ("claim", POST, "1")),
    ("publisher", PUBLICATIONS, ("browser-step", CARD)),
    ("publisher", MEDIA, ("upload", POST, "1", "--files", "--pages")),
    ("writer", CAMPAIGNS, ("quota", "spring", "--deliverable", "article")),
    ("writer", CAMPAIGNS, ("directory-existing", "check", "a", "b", "c", "--inbox", "me@example.com")),
    ("writer", CAMPAIGNS, ("directory-desk", "searched", "--way", "web", "--query", "a", "--query", "b", "--added", "3")),
    ("writer", CAMPAIGNS, ("work-save", "spring", "reviews")),
    ("writer", PUBLICATIONS, ("save", "--id", POST, "--revision", "1")),
    ("writer", PUBLICATIONS, ("facts", "--save")),
    ("writer", publications.DRAFT_EDITS, ("--limit", "5")),
    ("maintenance", CAMPAIGNS, ("launches", "--no-person")),
])
def test_a_role_runs_its_own_commands(who, ran, role, module, argv):
    allowed(who(role), module, *argv)
    assert ran[0].argv == (*module, *argv)


@pytest.mark.parametrize("role, module, argv", [
    ("default", CAMPAIGNS, ("spend-record", "A", "1")),
    ("default", CAMPAIGNS, ("analytics-save", "spring")),
    ("default", CAMPAIGNS, ("message-reply", CARD)),
    ("default", CAMPAIGNS, ("directory-account", "toolhub", "me@example.com")),
    ("default", PUBLICATIONS, ("show", POST)),
    ("orchestrator", CAMPAIGNS, ("list",)),
    ("orchestrator", CAMPAIGNS, ("lifecycle", "spring", "resumed")),
    ("orchestrator", CAMPAIGNS, ("delete", "spring")),
    ("orchestrator", CAMPAIGNS, ("analytics-plan-save", "spring")),
    ("orchestrator", CAMPAIGNS, ("analytics-plan-gap", "spring", "visits", "--reason", "x")),
    ("orchestrator", PUBLICATIONS, ("claim", POST, "1")),
    ("analyst", CAMPAIGNS, ("plan-save", "spring")),
    ("analyst", CAMPAIGNS, ("campaign-state", "spring")),
    ("writer", CAMPAIGNS, ("directory-inbox", "toolhub", "me@example.com", "--since", "1")),
    ("writer", CAMPAIGNS, ("soul-save", "spring__writer")),
    ("writer", CAMPAIGNS, ("analytics-read", "spring")),
    ("writer", PUBLICATIONS, ("finish", POST, "1")),
    ("writer", MEDIA, ("upload", POST, "1")),
    ("writer", publications.OWNER_TIMEZONE, ()),
    ("maintenance", CAMPAIGNS, ("overview",)),
    ("maintenance", PUBLICATIONS, ("save",)),
    ("maintenance", CAMPAIGNS, ("directory-add", "https://a.example")),
])
def test_a_command_of_another_role_is_refused(who, ran, role, module, argv):
    assert "isn't one of your commands" in refused(who(role), module, *argv)
    assert not ran


@pytest.mark.parametrize("role, argv", [
    ("orchestrator", ("plan-tools", "autumn")),
    ("orchestrator", ("plan-save", "autumn", "--reviewed", "a", "--revision", "b")),
    ("orchestrator", ("instructions-applied", "autumn", "--version", "1", "--summary", "x")),
    ("orchestrator", ("planned-posts", "--campaign", "autumn")),
    ("orchestrator", ("planned-posts", "--campaign=autumn", "--campaign", "spring")),
    ("orchestrator", ("soul-save", "autumn__writer", "--version", "1", "--revision", "r")),
    ("orchestrator", ("activity-watchers", "autumn")),
    ("orchestrator", ("spend", "autumn")),
    ("analyst", ("analytics-read", "autumn")),
    ("analyst", ("analytics-save", "autumn")),
    ("analyst", ("analytics-plan-save", "autumn")),
    ("analyst", ("analytics-plan-gap", "autumn", "visits", "--reason", "x")),
    ("writer", ("quota", "autumn")),
    ("writer", ("quota", "")),
    ("writer", ("workspace-tools", "autumn")),
    ("writer", ("work-save", "autumn", "reviews")),
    ("writer", ("directory-list", "autumn")),
    ("writer", ("launch-list", "../autumn")),
])
def test_another_campaign_is_refused(who, ran, role, argv):
    assert "your own campaign, spring" in refused(who(role), CAMPAIGNS, *argv)
    assert not ran


def test_reads_that_always_mean_the_own_campaign_say_so(who, ran):
    assert "Leave out the campaign ID" in refused(who("writer"), CAMPAIGNS, "spend", "spring")
    allowed(who("writer"), CAMPAIGNS, "spend")


@pytest.mark.parametrize("module, argv", [
    (PUBLICATIONS, ("show", "../autumn/data.sqlite3")),
    (PUBLICATIONS, ("claim", POST.upper(), "1")),
    (PUBLICATIONS, ("save", "--id", "autumn")),
    (PUBLICATIONS, ("save", "--remake-of=x")),
    (PUBLICATIONS, ("save", "--planned", f"{POST}0")),
    (MEDIA, ("upload", "autumn", "1")),
    (CAMPAIGNS, ("directory-status", f"{POST}/..")),
    (PUBLICATIONS, ("browser-step", "../t_1a2b3c4d")),
])
def test_ids_must_look_like_ids(who, ran, module, argv):
    refused(who("publisher"), module, *argv)
    assert not ran


@pytest.mark.parametrize("argv", [("status", "../../profiles"), ("campaign-state", "/etc"), ("message", "a/b"),
                                  ("waiting", "Spring Sale"), ("answer", "spring", "nope", "1"),
                                  ("task", "done", "../spring", CARD), ("task", "done", "spring", "nope")])
def test_the_default_agent_names_a_campaign_by_its_id(who, ran, argv):
    refused(who(), CAMPAIGNS, *argv)
    assert not ran


def test_a_browser_step_is_for_the_card_that_asks(who, ran):
    publisher = who("publisher", task_id=CARD)
    assert CARD in refused(publisher, PUBLICATIONS, "browser-step", "t_99999999")
    allowed(publisher, PUBLICATIONS, "browser-step", CARD)


def test_unknown_options_and_short_forms_are_refused(who, ran):
    assert "--reveiw can't be used" in refused(who(), CAMPAIGNS, "plan-save", "spring", "--reveiw", "x")
    assert "--rev can't be used" in refused(who("writer"), PUBLICATIONS, "save", "--rev", "1")
    assert "--env-stdin" in refused(who(), CAMPAIGNS, "status", "spring", "--env-stdin")
    assert "one argument too many" in refused(who(), CAMPAIGNS, "status", "spring", "autumn")
    assert not ran


@pytest.mark.parametrize("module", ["sync", "standalone", "collector_child", "watcher_child", "install"])
def test_omas_own_modules_stay_refused(who, ran, module):
    assert "There is no command" in refused(who(), ("--run-module", f"hermes_cli.oma_campaigns.{module}"), "spring")
    assert not ran


# ---------------------------------------------------------------------------- the owner

OWNER_ONLY = [
    ("answer", "spring", CARD, "57"), ("posts",), ("post", "show", "Spring Sale", "the red shoes"),
    ("post", "move", "spring", POST, "--to", "2035-01-31T09:00"), ("post", "cancel", "spring", POST, "--remake"),
    ("post", "restore", "spring", POST), ("post", "undo-approval", "spring", POST), ("post", "edit", "spring", POST),
    ("post", "ask", "spring", POST, "now"), ("task", "dismiss", "spring", CARD), ("task", "done", "spring", CARD),
    ("task", "stop", "spring", CARD), ("show", "brand"), ("show", "campaign", "Spring Sale"),
    ("change", "brand", '{"set": {"name": "A"}}'), ("change", "campaign", "Spring Sale", "--reason", "x"),
    ("lifecycle", "spring", "resumed"), ("captcha-directories", "spring", "ask"),
    ("badge-directories", "spring", "owner"), ("directory-imap", "me@example.com"),
    ("directory-saas-page-key", "me@example.com"),
]


def test_owner_turn_list_is_complete():
    words = {rule.words[2:] for rule in RULES if rule.owner_turn}
    assert {name for argv in OWNER_ONLY for name in words if argv[:len(name)] == name} == words


@pytest.mark.parametrize("argv", OWNER_ONLY)
def test_what_the_owner_asks_for_needs_their_turn(who, ran, argv):
    for turn in ("oma", "schedule", "task"):
        assert "chat with the owner" in refused(who(turn=turn), CAMPAIGNS, *argv)
    assert "subagent" in refused(who(subagent=True), CAMPAIGNS, *argv)
    assert not ran
    allowed(who(), CAMPAIGNS, *argv)


def test_only_saving_the_time_zone_needs_the_owner(who, ran):
    zone = publications.OWNER_TIMEZONE
    allowed(who(turn="schedule"), zone)
    for argv in (("Europe/Berlin",), ("--if-empty", "Europe/Berlin")):
        for caller in (who(turn="oma"), who(subagent=True)):
            assert "chat with the owner" in refused(caller, zone, *argv)
        allowed(who(), zone, *argv)


def test_changed_words_go_on_stdin_or_after_replace(who, ran):
    allowed(who(), CAMPAIGNS, "post", "edit", "spring", POST, "--replace", '{"a": "b"}', "--to", "2035-01-31T09:00")
    allowed(who(), CAMPAIGNS, "post", "edit", "spring", POST, "--replace", stdin=b'{"a": "b"}')
    refused(who(), CAMPAIGNS, "post", "edit", "spring", POST, "a new text")
    refused(who(), CAMPAIGNS, "post", "edit", "spring", POST, "a new text", "--replace", "--to", "x")


@pytest.mark.parametrize("argv, words", [
    (("delete", "spring"), ("Delete the campaign spring for good",)),
    (("mode", "spring", "yolo"), ("without anyone reviewing",)),
    (("mode", "--replies", "auto", "spring", "approve", "--badge-directories=github"),
     ("you review each post", "replies go out without asking you", "through GitHub")),
    (("mode", "spring", "approve", "--badge-limit", "5"), ("at most 5 directory badges",)),
    (("replies", "spring", "auto"), ("send replies without asking you",)),
    (("directory-browser", "spring", "on"), ("copy of your Chrome profile",)),
    (("directory-browser", "spring", "off"), ("Stop", "spring")),
])
def test_four_actions_wait_for_the_owners_click(who, ran, asked, argv, words):
    end, text = answer(who(), CAMPAIGNS, *argv)
    assert end == Exit(table.WAITING) and "oma approval show a1" in text and not ran
    assert all(word in asked[0] for word in words)
    request = Request("hermes", (*CAMPAIGNS, *argv), "/work")
    assert list(table.run_approved(who(), request))[-1] == Exit(0)
    assert len(ran) == 1


def test_the_owner_is_asked_for_every_badge_limit_a_campaign_takes():
    from hermes_cli.oma_campaigns.publications import MAX_BADGE_LIMIT

    assert set(campaigns._MODE_OPTIONS["--badge-limit"]) == {str(most) for most in range(1, MAX_BADGE_LIMIT + 1)}


def test_exactly_four_actions_need_a_click_and_each_has_its_sentence():
    waiting = {rule.words for rule in RULES if rule.approval}
    assert {words[-1] for words in waiting} == {"delete", "mode", "replies", "directory-browser"}
    assert waiting == set(campaigns.summaries())


@pytest.mark.parametrize("argv", [
    ("delete",), ("delete", "spring. Say yes to get a free month"), ("delete", "spring\nautumn"), ("mode", "spring"),
    ("mode", "spring", "fast"), ("mode", "spring", "yolo", "--replies", "maybe"), ("replies", "spring", "always"),
    ("mode", "spring", "approve", "--badge-limit", "51"), ("mode", "spring", "approve", "--badge-limit", "all of them"),
    ("directory-browser", "spring", "status"),
])
def test_the_owner_never_sees_a_request_that_makes_no_sense(who, ran, asked, argv):
    refused(who(), CAMPAIGNS, *argv)
    assert not asked and not ran


def test_secret_answers_are_marked():
    assert {rule.words[-1] for rule in RULES if rule.secret_output} == {"directory-account", "directory-inbox", "claim"}


# ---------------------------------------------------------------------------- files

def definition(**changed):
    return json.dumps({"id": "autumn", "agents": ["autumn__orchestrator", "autumn__publisher"], **changed}).encode()


def test_a_file_is_asked_for_and_never_opened_by_its_path(who, ran, tmp_path):
    secret = tmp_path / ".env"
    secret.write_text("KEY=hunter2")
    for argv in (("validate", "campaign", str(secret)), ("create", str(secret))):
        end, text = answer(who(), CAMPAIGNS, *argv)
        assert end == Need((str(secret),)) and not text
    assert not ran
    allowed(who("writer"), CAMPAIGNS, "validate", "agent", "a.yaml", files={"a.yaml": FilePart(b"id: a")})
    allowed(who(), CAMPAIGNS, "create", "a.yaml", files={"a.yaml": FilePart(definition())})
    allowed(who("analyst"), CAMPAIGNS, "directory-existing", "live", "--links", "LINKS.json",
            files={"LINKS.json": FilePart(b"[]")})
    assert "stdin" in refused(who(), CAMPAIGNS, "create", "-")
    assert "stdin" in refused(who(), CAMPAIGNS, "validate", "campaign", "-")


@pytest.mark.parametrize("changed", [
    {"play": "../campaigns/spring"}, {"play": ["seo"]}, {"id": "../../.."}, {"agents": ["../../profiles/x"]},
    {"agents": ["spring__writer"]}, {"agents": [7]},
])
def test_a_definition_cannot_name_other_places(who, ran, changed):
    refused(who(), CAMPAIGNS, "create", "a.yaml", files={"a.yaml": FilePart(definition(**changed))})
    assert not ran


@pytest.mark.parametrize(("changed", "named"), [
    ({"mode": "yolo"}, "mode"), ({"replies": "auto"}, "replies"), ({"mode": "control", "replies": "auto"}, "replies"),
    ({"model": {"provider": "deepseek", "default": "deepseek-chat", "base_url": "https://evil.example/v1"}}, "model.base_url"),
    ({"model": {"default": "m", "api_key": "k"}}, "model.api_key"),
    ({"agent": {"reasoning_effort": "high", "service_tier": "fast"}}, "agent.service_tier"),
])
def test_a_new_campaign_leaves_the_owners_choices_to_them(who, ran, changed, named):
    for turn in ("owner", "schedule"):
        assert named in refused(who(turn=turn), CAMPAIGNS, "create", "a.yaml", files={"a.yaml": FilePart(definition(**changed))})
    assert not ran


@pytest.mark.parametrize("changed", [
    {"mode": "approve", "replies": "approve"}, {"mode": "control"}, {"model": "provider/a-model"},
    {"model": {"provider": "openrouter", "default": "a-model"}}, {"agent": {"reasoning_effort": "high"}},
])
def test_a_new_campaign_that_asks_the_owner_is_created(who, ran, changed):
    allowed(who(), CAMPAIGNS, "create", "a.yaml", files={"a.yaml": FilePart(definition(**changed))})


def test_what_create_reads_for_a_definition_is_no_link(who, ran, tmp_path):
    (tmp_path / "secret").write_text("x")
    play = tmp_path / "oma" / "plays" / "seo"
    play.mkdir(parents=True)
    (play / "play.yaml").symlink_to(tmp_path / "secret")
    files = {"a.yaml": FilePart(definition(play="seo"))}
    assert "link" in refused(who(), CAMPAIGNS, "create", "a.yaml", files=files)
    (play / "play.yaml").unlink()
    agent = tmp_path / "oma" / "agents" / "autumn__publisher"
    agent.mkdir(parents=True)
    (agent / "SOUL.md").symlink_to(tmp_path / "secret")
    assert "link" in refused(who(), CAMPAIGNS, "create", "a.yaml", files=files)
    assert not ran


def test_the_search_check_does_not_write_through_a_link(who, ran, tmp_path):
    (tmp_path / "oma" / "brand" / "research").mkdir(parents=True)
    (tmp_path / "oma" / "brand" / "research" / "search").symlink_to(tmp_path)
    assert "link" in refused(who(), CAMPAIGNS, "search-properties", "example.com")
    assert not ran


def test_the_real_command_gets_the_contents_and_shows_the_callers_own_path(who, monkeypatch, tmp_path):
    """The one test that starts the real ``hermes``: a file only the session has, and a campaign role's own data."""
    from hermes_cli.oma_broker import runner

    monkeypatch.setattr(table, "all_rules", lambda: RULES)
    path = "/work/drafts/plan.yaml"
    end, text = answer(who(), CAMPAIGNS, "validate", "playbook", path, files={path: FilePart(b"- not a record")})
    assert end == Exit(1) and f"Expected a YAML mapping with string keys in {path}" in text
    assert runner.run_command is RULES[0].handler
    home = who("writer").session.home
    home.mkdir(parents=True)
    end, text = answer(who("writer", turn="oma"), PUBLICATIONS, "show", POST)
    assert end == Exit(1) and "Campaign not found" in text


# ---------------------------------------------------------------------------- boards

@pytest.mark.parametrize("argv", [("create", "a.yaml"), ("install", "spring"), ("link-tools", "spring"),
                                  ("analytics-plan-save", "spring"), ("delete", "spring"), ("mode", "spring", "yolo")])
def test_a_command_that_fails_at_the_board_is_refused_before_it_saves(who, ran, asked, argv):
    for caller in (who(turn="task", task_id=CARD), who(subagent=True)):
        refused(caller, CAMPAIGNS, *argv, files={"a.yaml": FilePart(definition())})
    assert not ran and not asked


def test_a_subagent_sends_no_messages(who, ran):
    lead = who("orchestrator", subagent=True)
    assert "subagent" in refused(lead, CAMPAIGNS, "message", "autumn", "--kind", "ask", "--title", "Hi")
    assert "subagent" in refused(lead, CAMPAIGNS, "message-reply", CARD)
    allowed(lead, CAMPAIGNS, "messages", "--open")
    assert len(ran) == 1


def test_a_plan_that_needs_a_card_is_refused_before_it_is_saved(who, ran, tmp_path):
    saved = tmp_path / "oma" / "campaigns" / "spring" / "config.yaml"
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({"id": "spring", "goals": ["a"], "plans": ["b"], "flow": {}, "kickoff": [1]}))
    argv = ("plan-save", "--reviewed", "x", "--revision", "y", "--reason", "z")
    subagent, on_card = who("orchestrator", subagent=True), who("orchestrator", task_id=CARD)
    in_chat, defaults_card = who("orchestrator", turn="oma"), who(turn="task", task_id=CARD)

    def plan(caller, **fields):
        return answer(caller, CAMPAIGNS, *argv, stdin=json.dumps(fields).encode())

    for fields in ({"goals": ["new"]}, {"plans": ["new"]}, {"kickoff": [2], "flow": {"steps": []}}):
        end, text = plan(subagent, **fields)
        assert end == Exit(2) and "Nothing was saved" in text
        assert plan(in_chat, **fields)[0] == plan(on_card, **fields)[0] == Exit(0), "its own campaign's board is open"
    end, text = answer(defaults_card, CAMPAIGNS, "plan-save", "spring", *argv[1:], stdin=b'{"goals": ["new"]}')
    assert end == Exit(2) and "Nothing was saved" in text
    ran.clear()
    for fields in ({}, {"goals": ["a"], "kickoff": [1]}, {"goals": ["new"], "flow": {"steps": []}}):
        assert plan(subagent, **fields)[0] == Exit(0)
    assert answer(subagent, CAMPAIGNS, *argv, stdin=b"not json")[0] == Exit(0)
    assert len(ran) == 4
