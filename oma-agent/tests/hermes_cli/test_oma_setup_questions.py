"""A play's setup questions: what the owner answers decides about the campaign's tools and reaches its plan, whether the
plan is still being written, is being installed, or was finished before they answered."""

from hashlib import sha256
from http.client import HTTPConnection
import importlib.util
import json
from pathlib import Path
import re
import sys
from threading import Lock, Thread

import pytest

from hermes_cli import kanban_db
from hermes_cli.config import atomic_config_replace, atomic_config_write
from hermes_cli.kanban_db_connect import connect_closing
from hermes_cli.oma_campaigns import lifecycle, plan_review, records, setup_questions
from hermes_cli.oma_campaigns.schema import validate_record
from hermes_cli.oma_campaigns.source import read_mapping
from hermes_cli.oma_workspace import onboarding, schedules, server
from hermes_cli.oma_workspace.errors import WorkspaceError
from hermes_yaml import safe_load
from tests import oma_campaign_fixtures

bundle = oma_campaign_fixtures.bundle
SKILLS = Path(__file__).resolve().parents[2] / "oma-bundle/skills/oma"
PLAYS = SKILLS / "oma-campaigns/plays"
VIDEO = ["fal-ai", "higgsfield-mcp", "kling", "byte-plus-ark", "openrouter"]
CODE, SYSTEM = "site-code", "site-system"


def play(name):
    return read_mapping(PLAYS / name / "play.yaml")


@pytest.fixture
def campaign(bundle, monkeypatch):
    """The demo campaign, made from a bundled play and still to be planned unless a test says otherwise."""
    home, source, main = bundle
    path = source / "campaigns/demo/config.yaml"
    state = {"setup": "planning"}
    monkeypatch.setattr(onboarding, "setup_states", lambda _home: {"demo": state["setup"]})
    monkeypatch.setattr(server, "query_campaign_composio", lambda _root, slugs, **_: (True, dict.fromkeys(slugs, False), None))

    def make(name, **fields):
        atomic_config_write(home / "oma/plays/demo/play.yaml", {**play(name), "id": "demo"})
        atomic_config_replace(path, {**read_mapping(path), "model": "provider/test-model", **fields})
        return home, source, path, main, state

    return make


@pytest.fixture
def plan_card(monkeypatch):
    """The onboarding board with the card that writes the demo campaign's plan."""
    kanban_db.create_board(onboarding.BOARD)
    with connect_closing(board=onboarding.BOARD) as conn:
        card = kanban_db.create_task(conn, title="Campaign 1", created_by=onboarding.BOARD, idempotency_key="onboarding:campaign-1")
    monkeypatch.setattr(onboarding, "onboarding_progress", lambda _home: {
        "setup": [{"campaignId": "demo", "card": "campaign-1", "state": "planning"}], "campaignIds": ["demo"], "cards": []})

    def status(value):
        with connect_closing(board=onboarding.BOARD) as conn:
            conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (value, card))

    def comments():
        with connect_closing(board=onboarding.BOARD) as conn:
            return [(comment.author, comment.body) for comment in kanban_db.list_comments(conn, card)]

    return status, comments


def tools_after(home, record, answers):
    setup_questions.apply(home, record, setup_questions.checked(setup_questions.play_questions(home, record), answers))
    return record["integrations"]


@pytest.mark.parametrize("name", sorted(path.parent.name for path in PLAYS.glob("*/play.yaml") if "questions" in read_mapping(path)))
def test_the_bundled_plays_ask_questions_the_console_can_show(name):
    data = play(name)
    assert setup_questions.problems(data["questions"]) == []
    # Every video tool the play offers can be picked, or an answer would take away one nobody could choose.
    offered = {tool for group in data.get("integration_groups", []) for tool in group["integrations"]}
    named = {tool for question in data["questions"] for option in question["options"] for tool in option.get("tools", [])}
    assert offered <= named


def test_questions_that_are_out_of_order_are_refused_and_never_asked(campaign):
    home, _, path, *_ = campaign("technical-seo-sweep")
    [first, second] = play("technical-seo-sweep")["questions"]
    yes, no = {"id": "yes", "label": "Yes", "tools": ["github"]}, {"id": "no", "label": "No"}
    for broken in ([], "ask", [{**first, "options": [yes]}], [first, first], [{**first, "after": SYSTEM}, second], [first, {**second, "after": []}],
                   [first, {**second, "after": [CODE, "gone"]}], [first, {**second, "after": [[CODE]]}], [first, {**second, "after": {"id": CODE}}],
                   [{**first, "options": [{**yes, "tools": ["no-such-tool"]}, no]}], [{**first, "options": [yes, {**no, "optional": True}]}],
                   [{**first, "hint": "x"}], [first, {**second, "after": CODE, "only": ["maybe"]}], [first, {**second, "only": ["yes"]}],
                   [{**first, "options": [yes, {**no, "jobs": {"trend-scan": "hourly"}}]}], [{**first, "options": [yes, {**no, "jobs": ["trend-scan"]}]}],
                   [{**first, "multiple": True, "options": [{**yes, "jobs": {"scan": "daily"}}, {**no, "jobs": {"scan": "weekly"}}]}],
                   [{**first, "options": [{**yes, "jobs": {"scan": "daily"}}, no]}, {**second, "options": [{**yes, "jobs": {"scan": "weekly"}}, no]}],
                   [{**first, "options": [{**yes, "install": "github"}, no]}], [{**first, "options": [yes, {**no, "install": "umami"}]}]):
        assert setup_questions.problems(broken), broken
    atomic_config_replace(home / "oma/plays/demo/play.yaml", {"questions": [{**first, "options": [yes]}]})
    assert setup_questions.projection(home, read_mapping(path)) == {}


def test_gemini_is_a_tool_of_the_campaign_only_when_the_owner_picks_it(campaign):
    """It is paid from the owner's Composio balance, so neither another pick nor "None" may leave it in, whether the plan
    listed it or not. An open question brings nothing."""
    home, _, path, *_ = campaign("product-social")
    for listed in ([], ["gemini"]):
        for picked, left in ((["gemini"], {"gemini"}), (["gemini", "kling"], {"gemini", "kling"}), (["kling"], {"kling"}), (["none"], set())):
            record = {**read_mapping(path), "integrations": ["instagram", *listed, *VIDEO],
                      "integration_groups": play("product-social")["integration_groups"]}
            assert set(tools_after(home, record, {"picture-tool": picked})) == {"instagram", *left}, (listed, picked)
            validate_record("campaign", record, path)
    record = {**read_mapping(path), "integrations": ["instagram"]}
    assert tools_after(home, record, {}) == ["instagram"]


def test_a_tool_paid_from_the_owners_balance_is_never_picked_ahead(campaign):
    """A brand whose site uses Gemini or fal.ai didn't ask OMA to spend on it. Kling needs the owner's sign-in first."""
    home, source, path, *_ = campaign("product-social")
    (source / "brand").mkdir(exist_ok=True)
    atomic_config_write(source / "brand/config.yaml", {
        "integrations": {key: {"status": "observed"} for key in ("gemini", "fal-ai", "kling")}})
    suggested = {question["id"]: question["suggested"] for question in setup_questions.projection(home, read_mapping(path))["questions"]}
    assert suggested["picture-tool"] == suggested["video-tool"] == ["kling"]


def test_videos_and_pictures_have_their_own_tools(campaign):
    """A tool stays when either answer picks it, and the limit is asked with a connected tool for either, not with Gemini alone."""
    home, _, path, *_ = campaign("product-social")
    for videos, pictures, left, limited in ((["kling"], ["fal-ai"], ["fal-ai", "kling"], True), (["none"], ["fal-ai"], ["fal-ai"], True),
                                            (["kling"], ["none"], ["kling"], True), (["kling"], ["kling"], ["kling"], True),
                                            (["none"], ["gemini"], ["gemini"], False), (["none"], ["none"], [], False)):
        record = {**read_mapping(path), "integrations": ["instagram", *VIDEO],
                  "integration_groups": play("product-social")["integration_groups"]}
        answers = {"video-tool": videos, "picture-tool": pictures, "video-limit": ["usd-25"]}
        assert tools_after(home, record, answers) == ["instagram", *left], answers
        given = setup_questions.checked(setup_questions.play_questions(home, record), answers)
        assert ("video-limit" in given) is limited, answers
    words = setup_questions.as_lines(setup_questions.described(home, read_mapping(path), {"video-tool": ["kling"], "picture-tool": ["fal-ai"]}))
    assert re.search(r"your videos\? Kling\n.*your pictures\?.* fal\.ai$", words), "the plan and the agents read which is for what"


def test_only_the_picked_video_tools_are_left(campaign):
    home, _, path, *_ = campaign("ugc")
    [group] = play("ugc")["integration_groups"]
    record = {**read_mapping(path), "integrations": ["youtube", *VIDEO], "integration_groups": [group],
              "integration_connections": {"composio": {"source": "composio", "integrations": ["fal-ai", "youtube"]}}}
    assert tools_after(home, record, {"video-tool": ["kling"], "video-limit": ["usd-40"]}) == ["youtube", "kling"]
    assert record["integration_groups"] == [{**group, "integrations": ["kling"]}], "still the one tool the start needs"
    assert record["integration_connections"] == {"composio": {"source": "composio", "integrations": ["youtube"]}}
    validate_record("campaign", record, path)
    # Another answer brings its tool back in the same group, and one left open changes nothing.
    assert tools_after(home, record, {"video-tool": ["fal-ai"]}) == ["youtube", "fal-ai"]
    assert record["integration_groups"] == [{**group, "integrations": ["fal-ai"]}]
    assert tools_after(home, record, {}) == ["youtube", "fal-ai"]


def test_a_picked_tool_of_an_optional_group_is_needed_before_the_start(campaign):
    home, source, path, *_ = campaign("product-social")
    [group] = play("product-social")["integration_groups"]
    assert group["needed"] == "none"
    record = {**read_mapping(path), "integrations": ["youtube", *VIDEO], "integration_groups": [group]}
    tools_after(home, record, {})
    assert record["integration_groups"] == [group], "an open question leaves them all optional"
    tools_after(home, record, {"video-tool": ["higgsfield"]})
    assert record["integration_groups"] == [{**group, "needed": "one", "integrations": ["higgsfield-mcp"]}]
    validate_record("campaign", record, path)
    # Taken back with None and picked again, it is needed again.
    tools_after(home, record, {"video-tool": ["none"]})
    assert "integration_groups" not in record
    tools_after(home, record, {"video-tool": ["kling", "byteplus"]})
    assert [item["needed"] for item in record["integration_groups"]] == ["one"]
    # BytePlus alone takes the owner's own key, which they may have no way to add here, so it holds nothing back.
    alone = {**read_mapping(path), "integrations": ["youtube", *VIDEO], "integration_groups": [group]}
    for changed in (record, alone):
        tools_after(home, changed, {"video-tool": ["byteplus"]})
        assert changed["integration_groups"] == [{**group, "integrations": ["byte-plus-ark"]}]
    # The screen shown while the plan is being written says the same.
    setup_questions.save(home, "demo", {"video-tool": ["higgsfield"]})
    early = server.campaign_tool_connections(source, "demo", Lock())
    assert early["early"] and [(item["needed"], item["integrations"]) for item in early["groups"]] == [("one", ["higgsfield-mcp"])]


def test_no_video_tool_leaves_none(campaign):
    home, _, path, *_ = campaign("product-social")
    record = {**read_mapping(path), "integrations": ["youtube", *VIDEO], "integration_groups": play("product-social")["integration_groups"]}
    assert tools_after(home, record, {"video-tool": ["none"]}) == ["youtube"]
    assert "integration_groups" not in record


@pytest.mark.parametrize("name", ["ugc", "product-social"])
def test_getanyapi_is_a_tool_of_the_campaign_only_after_a_yes(campaign, name):
    home, _, path, *_ = campaign(name)
    record = {**read_mapping(path), "integrations": ["youtube"]}
    assert tools_after(home, record, {"trend-research": ["no"]}) == ["youtube"]
    assert tools_after(home, record, {"trend-research": ["yes"]}) == ["youtube", "getanyapi"]
    assert tools_after(home, record, {}) == ["youtube", "getanyapi"], "an open question changes nothing"
    assert tools_after(home, record, {"trend-research": ["no"]}) == ["youtube"]


def test_a_private_repository_brings_github_and_an_unsure_owner_is_not_held_back(campaign):
    home, _, path, *_ = campaign("technical-seo-sweep")
    record = {**read_mapping(path), "integrations": ["google-search-console", "wordpress"]}
    assert tools_after(home, record, {CODE: ["unsure"]}) == ["google-search-console", "wordpress", "github"]
    [group] = record["integration_groups"]
    assert (group["needed"], group["integrations"]) == ("none", ["github"])
    validate_record("campaign", record, path)
    tools_after(home, record, {CODE: ["unsure"]})
    assert record["integration_groups"] == [group], "asked twice, offered once"
    assert "github" in tools_after(home, record, {CODE: ["yes"]}) and "integration_groups" not in record
    assert tools_after(home, record, {CODE: ["no"], SYSTEM: ["own-code"]}) == ["google-search-console"]


def test_an_app_is_installed_only_after_the_owners_own_yes(campaign):
    home, source, path, *_ = campaign("seo-blog-engine")
    record = read_mapping(path)
    questions = setup_questions.play_questions(home, record)
    yes = {"blog-home": ["none-yet"], "oma-blog": ["yes"]}
    assert setup_questions.checked(questions, yes) == yes
    # Where there is a blog, installing one is not asked, although that answer brings a tool too.
    assert setup_questions.checked(questions, {**yes, "blog-home": ["wordpress"]}) == {"blog-home": ["wordpress"]}
    for answers, apps in ((yes, {"wordpress"}), ({**yes, "oma-blog": ["no"]}, set()), ({"blog-home": ["none-yet"]}, set())):
        setup_questions.save(home, "demo", answers)
        assert setup_questions.installs(home, record) == apps
        assert "wordpress" in tools_after(home, {**record, "integrations": []}, answers), "their own blog can still be connected"
    # The planner hears that OMA does it, so it plans no step for it; of a no it hears nothing more.
    said, refused = (setup_questions.as_lines(setup_questions.described(home, record, {**yes, "oma-blog": [answer]})) for answer in ("yes", "no"))
    assert "OMA installs WordPress" in said and "OMA installs" not in refused
    (source / "brand").mkdir(exist_ok=True)
    atomic_config_write(source / "brand/config.yaml", {
        "integrations": {key: {"status": "observed"} for key in ("wordpress", "umami", "google-analytics")}})
    suggested = {question["id"]: question["suggested"] for question in setup_questions.projection(home, record)["questions"]}
    assert suggested == {"blog-home": ["wordpress"], "oma-blog": [], "visits": ["google-analytics"], "oma-visits": []}


def test_an_installed_app_is_connected_once_it_runs_and_a_disconnect_stays(campaign, monkeypatch):
    home, source, path, main, state = campaign("seo-blog-engine", integrations=["wordpress"])
    app = {"instance_id": "inst_0123456789ab", "app_id": "wordpress", "deployment_id": "5b0b3a5e-3a0c-4a51-9a53-0f4f2b1c9d11"}
    host = {"state": "starting", "url": "https://blog.example.com"}
    monkeypatch.setattr(server.bindings, "local_status", lambda _home, key, *_: (
        (host["state"], [{**app, **host}]) if key == "wordpress" else ("missing", [])))
    monkeypatch.setattr(server, "preflight_integration_binding", lambda *_: (None, None))
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0

    def row():
        rows = server.campaign_tool_connections(source, "demo", Lock())["integrations"]
        return next(row for row in rows if row["id"] == "wordpress")

    host["state"] = "running"
    setup_questions.save(home, "demo", {"blog-home": ["none-yet"], "oma-blog": ["no"]})
    assert row()["binding"] is None, "nobody asked for it"
    setup_questions.save(home, "demo", {"blog-home": ["none-yet"], "oma-blog": ["yes"]})
    host["state"] = "starting"
    assert row()["binding"] is None
    host["state"] = "running"
    assert row()["binding"] == {"source": "oma-managed", **app}
    server.update_campaign_integration_connection(source, "demo", {
        "revision": sha256(path.read_bytes()).hexdigest(), "integration_id": "wordpress", "binding": None}, Lock())
    assert row()["binding"] is None


def test_answers_are_checked_against_what_was_asked(campaign):
    home, _, path, *_ = campaign("product-social")
    questions = setup_questions.play_questions(home, read_mapping(path))
    # The limit is only asked with a tool to spend it on.
    assert setup_questions.checked(questions, {"video-limit": ["usd-10"], "video-tool": ["none"]}) == {"video-tool": ["none"]}
    assert setup_questions.checked(questions, {"video-tool": []}) == {}
    for wrong in ({"video-tool": ["none", "kling"]}, {"video-tool": ["kling"], "video-limit": ["usd-10", "usd-25"]},
                  {"video-tool": ["sora"]}, {"colour": ["red"]}, {"video-tool": "kling"}, ["kling"]):
        with pytest.raises(ValueError):
            setup_questions.checked(questions, wrong)


def test_the_research_picks_answers_ahead_until_the_owner_gives_theirs(campaign):
    home, source, path, *_ = campaign("technical-seo-sweep")
    record = read_mapping(path)

    def shown():
        view = setup_questions.projection(home, record)
        return {question["id"]: question["suggested"] for question in view["questions"]}, view.get("answers")

    assert shown() == ({CODE: [], SYSTEM: []}, None)
    (source / "brand").mkdir(exist_ok=True)
    atomic_config_write(source / "brand/config.yaml", {
        "integrations": {"wordpress": {"status": "observed"}, "webflow": {"status": "not_detected"}},
        "channels": {"social": [{"platform": "github", "status": "verified"}]}})
    assert shown() == ({CODE: ["yes"], SYSTEM: ["wordpress"]}, None)
    setup_questions.save(home, "demo", {})
    assert shown()[1] == {}, "they went on without an answer"


def test_answers_reach_the_plan_while_it_is_written_and_show_only_the_picked_tools(campaign, plan_card):
    home, source, path, *_ = campaign("ugc")
    _, comments = plan_card
    before = path.read_bytes()
    answers = {"video-tool": ["kling"], "video-limit": ["usd-80"]}
    assert onboarding.answer_setup_questions(home, "the console user", "demo", answers) == {"saved": True}
    [(author, body)] = comments()
    assert author == "the console user (owner)" and body.startswith("Setup answers")
    assert "- Which video tool do you want to use? Kling\n- What is the most it may cost in a month? $80" in body
    assert setup_questions.unused(home, read_mapping(path), "planned") == {}
    onboarding.answer_setup_questions(home, "the console user", "demo", answers)
    assert len(comments()) == 1, "the same answers again say nothing new"
    onboarding.answer_setup_questions(home, "the console user", "demo", {})
    onboarding.answer_setup_questions(home, "the console user", "demo", {})
    assert [body.rpartition("\n")[2] for _, body in comments()[1:]] == ["Every question is open again."], "taken back, once"
    onboarding.answer_setup_questions(home, "the console user", "demo", answers)
    assert len(comments()) == 3 and "Kling" in comments()[-1][1]

    early = server.campaign_tool_connections(source, "demo", Lock())
    assert early["early"] and [row["id"] for row in early["integrations"] if row.get("group")] == ["kling"]
    assert path.read_bytes() == before, "nothing is saved on a campaign without a plan"

    with pytest.raises(WorkspaceError) as unknown:
        onboarding.answer_setup_questions(home, "the console user", "other", answers)
    assert unknown.value.status == 409


def promote(home, source, path, **fields):
    """Replace the draft with the finished plan, as the onboarding board does."""
    spec = importlib.util.spec_from_file_location("oma_board_script", SKILLS / "oma-onboarding/scripts/board.py")
    board = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = board  # its dataclasses look their module up
    try:
        spec.loader.exec_module(board)
        staged = source / "staging/demo.yaml"
        atomic_config_write(staged, {**read_mapping(path), **fields})
        board._promote_campaign_draft(home, path, staged)
    finally:
        del sys.modules[spec.name]


def scan(source, schedule=None):
    """The schedule of the demo worker's trend scan, after declaring it when one is given."""
    path = source / "agents/demo__worker/config.yaml"
    if schedule is not None:
        atomic_config_replace(path, {**read_mapping(path), "jobs": [
            {"id": "trend-scan", "schedule": schedule, "timezone": "Europe/Berlin", "repeat": 3, "prompt": "Scan."},
            {"id": "comment-check", "schedule": "5 8 * * *", "prompt": "Read comments."}]})
    jobs = {job["id"]: job for job in read_mapping(path)["jobs"]}
    assert jobs["comment-check"]["schedule"] == "5 8 * * *" and jobs["trend-scan"]["timezone"] == "Europe/Berlin"
    return jobs["trend-scan"]["schedule"]


@pytest.mark.parametrize("level, declared, runs", [
    ("no", "17 9 * * *", "17 9 * * 2"), ("light", "17 9 * * 5", "17 9 * * 5"), ("yes", "17 9 * * *", "17 9 * * 1,4"),
    ("yes", "17 9 * * 2,5", "17 9 * * 2,5"), ("deep", "17 9 * * 1,4", "17 9 * * *"),
    ("yes", "0 9 * * MON,THU", "0 9 * * MON,THU"), ("yes", "0 9 * * 0,7", "0 9 * * 1,4"), ("deep", "0 9,18 * * *", "0 9 * * *"),
    ("deep", "0 9 * * 0-7", "0 9 * * 0-7"), ("yes", "0 9,18 * * fri", "0 9,18 * * fri"), ("light", "0 9 * * fri-sun", "0 9 * * 2")])
def test_the_research_level_sets_how_often_the_scan_runs_whatever_the_plan_declared(campaign, plan_card, level, declared, runs):
    home, source, path, *_ = campaign("product-social")
    scan(source, declared)
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": [level]})
    promote(home, source, path)
    assert scan(source) == runs
    assert setup_questions.unused(home, read_mapping(path), "applied") == {}
    assert setup_questions.unscheduled(home, read_mapping(path)) == {}


def test_a_scan_with_another_kind_of_schedule_gets_the_owners_pace_too(campaign, plan_card):
    home, source, path, *_ = campaign("ugc")
    scan(source, "every 1d")
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["yes"]})
    promote(home, source, path)
    minute, hour, *days = scan(source).split()
    assert int(minute) < 60 and 7 <= int(hour) < 19 and days == ["*", "*", "1,4"]
    assert "repeat" not in read_mapping(source / "agents/demo__worker/config.yaml")["jobs"][0], "it doesn't end after 3 scans"


def test_a_level_changed_after_the_installation_moves_the_scan_once(campaign, plan_card):
    home, source, path, main, state = campaign("product-social")
    scan(source, "17 9 * * 1,4")
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    assert main(["lifecycle", "demo", "paused"]) == 0
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["deep"]})
    server.campaign_tool_connections(source, "demo", Lock())
    assert scan(source) == "17 9 * * *" and "getanyapi" in read_mapping(path)["integrations"]
    [native] = [job for job in json.loads((home / "profiles/demo__worker/cron/jobs.json").read_text(encoding="utf-8"))["jobs"]
                if job["name"] == "oma:trend-scan"]
    assert native["schedule_display"] == "17 9 * * *", "the installed job moved with its declaration"
    # What the owner sets by hand afterwards stays.
    scan(source, "30 6 * * 3")
    server.campaign_tool_connections(source, "demo", Lock())
    assert scan(source) == "30 6 * * 3"
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["deep"], "visits": ["posthog"]})
    server.campaign_tool_connections(source, "demo", Lock())
    assert "posthog" in read_mapping(path)["integrations"] and scan(source) == "30 6 * * 3", "another answer moves no scan"


def test_a_level_changed_just_before_the_start_counts_and_a_later_start_changes_nothing(campaign, plan_card):
    home, source, path, main, state = campaign("product-social")
    scan(source, "17 9 * * 1,4")
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["deep"]})
    assert main(["lifecycle", "demo", "paused"]) == 0
    assert main(["lifecycle", "demo", "resumed"]) == 0
    assert scan(source) == "17 9 * * *"
    assert main(["lifecycle", "demo", "paused"]) == 0
    scan(source, "30 6 * * 3")
    assert main(["lifecycle", "demo", "resumed"]) == 0
    assert scan(source) == "30 6 * * 3"


def test_an_answer_taken_back_gives_the_scan_the_plays_own_pace_again(campaign, plan_card):
    home, source, path, main, state = campaign("product-social")
    scan(source, "17 9 * * 1,4")
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    assert main(["lifecycle", "demo", "paused"]) == 0
    for answers, runs in (({"trend-research": ["deep"]}, "17 9 * * *"), ({}, "17 9 * * 1,4")):
        onboarding.answer_setup_questions(home, "the console user", "demo", answers)
        server.campaign_tool_connections(source, "demo", Lock())
        assert scan(source) == runs


def test_a_job_that_is_not_there_yet_gets_its_pace_once_it_is(campaign, plan_card):
    home, source, path, *_ = campaign("ugc")
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["light"]})
    promote(home, source, path)
    assert setup_questions.unscheduled(home, read_mapping(path)) == {"trend-scan": "weekly"}
    scan(source, "17 9 * * *")
    assert schedules.settle_setup_schedules(source, "demo") and scan(source) == "17 9 * * 2"


def test_an_answer_saved_while_the_campaign_starts_is_not_lost(campaign, plan_card, monkeypatch, capsys):
    home, source, path, main, state = campaign("product-social")
    scan(source, "17 9 * * 1,4")
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    assert main(["lifecycle", "demo", "paused"]) == 0
    settle = lifecycle.settle_setup_schedules

    def then_answer(*args):
        done = settle(*args)
        onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["deep"]})
        return done

    with monkeypatch.context() as patched:
        patched.setattr(lifecycle, "settle_setup_schedules", then_answer)
        assert main(["lifecycle", "demo", "resumed"]) != 0 and read_mapping(path)["lifecycle_state"] == "paused"
    assert main(["lifecycle", "demo", "resumed"]) == 0 and scan(source) == "17 9 * * *"


def test_a_schedule_that_could_not_be_changed_is_tried_again_and_holds_back_no_tool(campaign, plan_card, monkeypatch, capsys):
    home, source, path, main, state = campaign("product-social")
    scan(source, "17 9 * * *")
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    assert main(["lifecycle", "demo", "paused"]) == 0
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["light"]})

    def busy(*_args):
        raise WorkspaceError(503, "Could not update the agent's native schedule.")

    with monkeypatch.context() as patched:
        patched.setattr(schedules, "follow_setup_answers", busy)
        server.campaign_tool_connections(source, "demo", Lock())
        assert main(["lifecycle", "demo", "resumed"]) != 0, "a start would leave the scan at the wrong pace for good"
        assert read_mapping(path)["lifecycle_state"] == "paused"
    assert scan(source) == "17 9 * * *" and "getanyapi" in read_mapping(path)["integrations"]
    server.campaign_tool_connections(source, "demo", Lock())
    assert scan(source) == "17 9 * * 2"


def test_the_scout_reads_the_level_in_the_campaigns_record(campaign, plan_card):
    home, _, path, *_ = campaign("ugc")
    data = play("ugc")
    for question in data["questions"]:
        question["ask"] = question["ask"].replace(" Prices", "\nPrices")  # a line break never leaves the comment
    atomic_config_replace(home / "oma/plays/demo/play.yaml", {**data, "id": "demo"})
    assert "Answered at the setup" not in records.campaign_record("demo")
    onboarding.answer_setup_questions(home, "the console user", "demo", {"trend-research": ["light"]})
    shown = records.campaign_record("demo")
    assert re.search(r"(?m)^# Answered at the setup: How much trend research\?.* Light: once a week, \$1$", shown)
    assert safe_load(shown)["id"] == "demo"
    answers = path.parent / setup_questions.FILE
    answers.unlink()
    answers.mkdir()
    assert safe_load(records.campaign_record("demo"))["id"] == "demo", "answers nobody can read don't hide the record"


def test_the_finished_plan_takes_the_answers_as_it_replaces_the_draft(campaign, plan_card):
    home, source, path, *_ = campaign("ugc")
    onboarding.answer_setup_questions(home, "the console user", "demo", {"video-tool": ["kling"]})
    # The planner left the group out and kept a tool the owner didn't pick.
    promote(home, source, path, integrations=["youtube", "fal-ai"])
    saved = read_mapping(path)
    assert saved["integrations"] == ["youtube", "kling"]
    assert saved["integration_groups"][0]["integrations"] == ["kling"]
    assert setup_questions.unused(home, saved, "applied") == {}


def test_answers_after_the_plan_was_written_change_the_tools_once_and_its_plan_at_the_start(campaign, plan_card, capsys):
    home, source, path, main, state = campaign("technical-seo-sweep", integrations=["google-search-console"])
    status, comments = plan_card
    status("done")
    onboarding.answer_setup_questions(home, "the console user", "demo", {CODE: ["yes"], SYSTEM: ["own-code"]})
    assert comments() == [], "nobody reads a finished card"
    state["setup"] = "installing"
    server.campaign_tool_connections(source, "demo", Lock())
    assert read_mapping(path)["integrations"] == ["google-search-console"], "its installation is not disturbed"

    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    result = server.campaign_tool_connections(source, "demo", Lock())
    assert [row["id"] for row in result["integrations"]] == ["google-search-console", "github"]
    # What the owner changes by hand afterwards stays.
    server.update_campaign_integrations(source, "demo", {
        "revision": sha256(path.read_bytes()).hexdigest(), "integration_id": "github", "action": "remove"}, Lock())
    assert [row["id"] for row in server.campaign_tool_connections(source, "demo", Lock())["integrations"]] == ["google-search-console"]

    assert main(["lifecycle", "demo", "resumed"]) == 0
    assert main(["lifecycle", "demo", "paused"]) == 0
    assert main(["lifecycle", "demo", "resumed"]) == 0
    with connect_closing(board="campaign-demo") as conn:
        [card] = [task for task in kanban_db.list_tasks(conn) if task.created_by == plan_review.AUTHOR]
    assert "What does your site run on? Our own code" in card.body and "tools changed" not in card.body
    assert plan_review.plan_tools(home, "demo")["setup_answers"][1] == {
        "question": "What does your site run on?", "answer": "Our own code"}
    with pytest.raises(WorkspaceError) as started:
        onboarding.answer_setup_questions(home, "the console user", "demo", {CODE: ["no"]})
    assert started.value.status == 409


def test_a_campaign_without_first_tasks_takes_answers_until_it_first_starts_and_shows_them_as_long(campaign, plan_card):
    home, source, path, main, state = campaign("technical-seo-sweep", integrations=["google-search-console"])
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    assert "kickoff" not in read_mapping(path)

    def shown():
        return server.records(source)["campaigns"][0]

    onboarding.answer_setup_questions(home, "the console user", "demo", {CODE: ["yes"]})
    assert shown()["answers"] == {CODE: ["yes"]} and shown()["questions"], "going back shows them, so nothing is wiped"
    for target in ("resumed", "paused"):
        assert main(["lifecycle", "demo", target]) == 0
        assert "questions" not in shown() and "answers" not in shown()
        with pytest.raises(WorkspaceError) as started:
            onboarding.answer_setup_questions(home, "the console user", "demo", {CODE: ["no"]})
        assert started.value.status == 409


def test_answers_reach_a_plan_review_that_is_already_open(campaign, plan_card):
    home, _, path, main, state = campaign("technical-seo-sweep", integrations=["google-search-console"])
    plan_card[0]("done")
    state["setup"] = "installed"
    assert main(["install", "demo"]) == 0
    record = read_mapping(path)
    with connect_closing(board="campaign-demo") as conn:
        card = kanban_db.create_task(conn, title="Update the plan", assignee=record["orchestrator"], created_by=plan_review.AUTHOR)
    onboarding.answer_setup_questions(home, "the console user", "demo", {SYSTEM: ["own-code"]})
    for _ in range(2):
        plan_review.on_resume(home, record, "campaign-demo")
    with connect_closing(board="campaign-demo") as conn:
        assert [task.id for task in kanban_db.list_tasks(conn) if task.created_by == plan_review.AUTHOR] == [card]
        [comment] = kanban_db.list_comments(conn, card)
    assert "What does your site run on? Our own code" in comment.body


def test_the_console_reads_the_questions_and_sends_the_answers(campaign, plan_card):
    _, source, *_ = campaign("technical-seo-sweep")
    key = "a" * 64
    with server.WorkspaceHTTPServer(("127.0.0.1", 0), source, key) as http:
        worker = Thread(target=http.serve_forever)
        worker.start()

        def request(method, where, body=None):
            conn = HTTPConnection(*http.server_address, timeout=10)
            try:
                conn.request(method, where, None if body is None else json.dumps(body),
                             {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        def shown():
            return request("GET", "/workspace")[1]["campaigns"][0]

        try:
            assert [question["id"] for question in shown()["questions"]] == [CODE, SYSTEM] and "answers" not in shown()
            send = "/workspace/onboarding/answers"
            assert request("POST", send, {"campaignId": "demo", "answers": {CODE: ["yes"]}}) == (200, {"saved": True})
            assert shown()["answers"] == {CODE: ["yes"]}
            assert request("POST", send, {"campaignId": "demo", "answers": {CODE: ["maybe"]}})[0] == 422
            assert request("POST", send, {"campaignId": "demo"})[0] == 422
            assert shown()["answers"] == {CODE: ["yes"]}
        finally:
            http.shutdown()
            worker.join()
