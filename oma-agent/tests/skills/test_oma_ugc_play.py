"""The `ugc` play: creator-style product videos. It is not offered for new campaigns any more: `product-social` makes these
videos. Campaigns made from it still read its rules, so they have to hold together."""

import json
import os
import re
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import pytest

import hermes_yaml as yaml
from hermes_cli.oma_campaigns.integrations import integration_catalog

SKILLS = Path(__file__).resolve().parents[2] / "oma-bundle/skills"
CAMPAIGNS = SKILLS / "oma/oma-campaigns"
FOLDER = CAMPAIGNS / "plays/ugc"
RULES = (FOLDER / "rules.md").read_text(encoding="utf-8")
PLAY = yaml.safe_load((FOLDER / "play.yaml").read_text(encoding="utf-8"))
ROLES = {role["role"]: role for role in PLAY["roster"]}
LIMITS = PLAY["limits"]
CARDS = PLAY["kickoff"]


def _section(heading, text=RULES):
    return text.split(f"\n## {heading}\n")[1].split("\n## ")[0]


def _cadence(item):
    return next(each["cadence"] for each in PLAY["deliverables"] if each["id"] == item)


def _needs(number):
    """Every kickoff card that is done before card *number* starts."""
    before = set(CARDS[number - 1]["after"])
    return before.union(*(_needs(card) for card in before))


def _card(owner, words):
    return next(n for n, card in enumerate(CARDS, start=1) if card["owner"] == owner and words in card["title"])


def _anchors(text):
    return {re.sub(r"[^\w\- ]", "", line.lstrip("# ").lower()).replace(" ", "-")
            for line in text.splitlines() if line.startswith("#")}


def test_the_play_validates(tmp_path):
    root = SKILLS.parents[1]
    result = subprocess.run(
        [sys.executable, str(CAMPAIGNS / "scripts/plays.py"), "validate", "ugc", "--home", str(tmp_path), "--json"],
        capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "PYTHONPATH": str(root)})
    answer = json.loads(result.stdout)
    assert result.returncode == 0 and answer["errors"] == [] and answer["warnings"] == [], result.stdout


def test_no_new_campaign_is_offered_the_play_and_old_ones_still_find_it(tmp_path):
    def plays(*command):
        result = subprocess.run(
            [sys.executable, str(CAMPAIGNS / "scripts/plays.py"), *command, "--home", str(tmp_path), "--json"],
            capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "PYTHONPATH": str(SKILLS.parents[1])})
        assert result.returncode == 0, result.stdout
        return json.loads(result.stdout)

    offered = {play["id"] for play in plays("list")["plays"]}
    catalog = yaml.safe_load((CAMPAIGNS / "plays/catalog.yaml").read_text(encoding="utf-8"))
    assert "product-social" in offered and "ugc" not in offered
    assert {play["id"] for play in catalog["plays"]} == offered
    assert Path(plays("show", "ugc")["rules_md"]) == FOLDER / "rules.md"
    plays("new", "my-own", "--from", "ugc")
    assert "my-own" in {play["id"] for play in plays("list")["plays"]}, "the owner's copy is offered"


def test_only_the_role_that_reads_nothing_from_strangers_has_a_terminal():
    maker = ROLES["video-maker"]
    assert maker["untrusted_input"] is False and not maker.get("reads")
    assert {"terminal", "vision", "integrations"} <= set(maker["toolsets"])
    assert not {"web", "browser"} & set(maker["toolsets"])
    assert "uses connected apps for the video tool only" in _section("Non-negotiables") and "Uses connected apps for the video tool only" in maker["does"]
    others = {name: role for name, role in ROLES.items() if name != "video-maker"}
    assert set(others) == {"orchestrator", "scout", "writer", "publisher"}
    for name, role in others.items():
        assert role["untrusted_input"] is True and role["reads"] and "terminal" not in role["toolsets"], name
    assert [name for name, role in ROLES.items() if role.get("writes")] == ["publisher"]
    assert {"integrations", "vision"} <= set(ROLES["writer"]["toolsets"])
    assert "reads no comments, messages or `trends.md`" in _section("Non-negotiables")


def test_the_scout_hands_over_ideas_inside_its_caps_and_nothing_waits_for_it():
    scout = ROLES["scout"]
    assert {"integrations", "vision"} <= set(scout["toolsets"]) and "ugc-video" in scout["skills"]
    assert [(job["id"], job["cadence"]) for job in PLAY["jobs"] if job["owner"] == "scout"] == [("trend-scan", "2/week")]
    assert "`getanyapi`" in str(PLAY["requires"]) and integration_catalog()["getanyapi"]["instant"] is True

    rules = _section("The scout's list")
    guide = (CAMPAIGNS / "references/trend-scouting.md").read_text(encoding="utf-8")
    assert "trend-scouting.md#for-creator-style-videos)" in rules and "GETANYAPI_TIKTOK_TOP_ADS_SEARCH" in _section("For creator-style videos", guide)
    assert "trend-scouting.md#two-scouts-in-one-brand)" in rules
    shared, alone, first = (LIMITS[f"max_trend_usd_{name}"] for name in ("per_scan_with_a_shared_list", "per_scan", "first_research"))
    assert 0 < shared < alone < first
    assert all(f"${amount:.2f}" in rules for amount in (shared, alone, first))
    assert float(re.search(r"--budget (\d\.\d+)", rules)[1]) <= shared
    assert "oma-video-research" in scout["skills"]
    picking = _section("Picking the idea")
    assert f"at most {LIMITS['max_trend_ideas_per_month']} ideas a month (`max_trend_ideas_per_month`)" in picking
    assert "`max_scout_openings_per_idea`" in picking
    assert LIMITS["max_scout_openings_per_idea"] < LIMITS["min_openings_per_idea"]
    assert LIMITS["max_trend_ideas_per_month"] < LIMITS["max_new_ideas_per_month"]
    assert "references/video-ideas.md" in picking

    card = next(n for n, each in enumerate(CARDS, start=1) if each["owner"] == "scout")
    assert {_card("orchestrator", "facts"), _card("video-maker", "material")} <= _needs(card)
    assert all(card not in _needs(n) for n in range(1, len(CARDS) + 1))


def test_nothing_is_paid_for_before_the_owner_says_yes_to_the_quote():
    quote, ask = _card("writer", "price"), _card("orchestrator", "yes to the quote")
    films, verdicts, cuts, choice = (_card("video-maker", "Make the trial films"), _card("writer", "Judge"), _card("video-maker", "Finish"),
                                     _card("orchestrator", "which one to keep"))
    order = [quote, ask, films, verdicts, cuts, choice]
    assert all(before in _needs(card) for before, card in pairwise(order))
    assert "make nothing yet" in CARDS[quote - 1]["task"]
    assert all("needs_input" in CARDS[card - 1]["task"] for card in (ask, choice))
    budget = next(slot for slot in PLAY["slots"] if slot["id"] == "monthly_video_budget")
    assert budget["required"] is True and budget["source"] == "user"
    trial = _section("The trial")
    assert "`needs_input`" in trial and "Never read silence as a yes to a payment." in trial
    assert f"Without an answer in {LIMITS['days_to_wait_for_the_trial_choice']} days we take hands." in trial


@pytest.mark.parametrize("unit, sign", [("usd", "$"), ("credits", "")])
def test_the_money_rules_state_the_limits_of_the_play(unit, sign):
    money = _section("Money")
    video, month = LIMITS[f"max_{unit}_per_video"], LIMITS[f"max_{unit}_per_month"]
    assert 0 < video * LIMITS["max_new_ideas_per_month"] <= month
    for name, value in ((f"max_{unit}_per_video", video), (f"max_{unit}_per_month", month)):
        row = next(line for line in money.splitlines() if line.startswith("|") and f"`{name}`" in line)
        assert f"| {sign}{value:,} |" in row
    assert f"over {LIMITS['stop_at_percent_of_budget']} % of a limit (`stop_at_percent_of_budget`)" in money
    assert f"at most {LIMITS['max_takes_per_video']} for one video" in money
    assert f"At most {LIMITS['max_retakes_per_video']} of them are second tries" in money
    assert LIMITS["max_openings_per_idea"] + LIMITS["max_retakes_per_video"] < LIMITS["max_takes_per_video"]
    assert "spend-record" in money


def test_the_honesty_rules_are_limits_too():
    honesty = _section("Honesty")
    assert LIMITS["made_up_customer_claims"] == 0 and "(`made_up_customer_claims: 0`)" in honesty
    assert "no label in the picture" in honesty and "`mark_ai.py`" in honesty
    assert LIMITS["ads_bought"] == 0 and "(`ads_bought: 0`)" in _section("Files for the owner's ads")
    assert "health, money or the law" in str(PLAY["fits"]["avoid_when"])


def test_one_video_a_day_on_an_account_and_a_week_that_fits_its_limits():
    clips = yaml.safe_load((CAMPAIGNS / "plays/clips/play.yaml").read_text(encoding="utf-8"))["limits"]
    shared = "max_videos_per_account_per_day_all_campaigns"
    assert LIMITS[shared] == clips[shared] == 1
    accounts = _section("Shared accounts")
    assert "media-shelf" in ROLES["orchestrator"]["skills"] and f"`{shared}`" in accounts
    assert "#several-campaigns-on-one-account)" in accounts and "#one-campaign-answers-the-comments)" in accounts

    rows = {cells[0]: cells for line in _section("The week").splitlines()
            if (cells := [cell.strip() for cell in line.strip("|").split("|")])[0] in ("light", "standard")}
    week = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    for tier, (_, _, openings, *channels) in rows.items():
        assert LIMITS["min_openings_per_idea"] <= int(openings) <= LIMITS["max_openings_per_idea"], tier
        for cell, limit in zip(channels, ("max_reels_per_week", "max_shorts_per_week", "max_tiktok_videos_per_week")):
            count, names = cell.split(": ")
            days = [week.index(day.strip().lower()) for day in names.split(",")]
            assert int(count) == len(days) <= LIMITS[limit], (tier, cell)
            gaps = [later - day for day, later in pairwise(days)]
            assert min(gaps) >= LIMITS["min_days_between_openings_of_one_idea"], (tier, cell)
    assert set(rows) == {"light", "standard"}
    assert LIMITS["max_shorts_per_week"] == LIMITS["max_openings_per_idea_on_youtube"] < LIMITS["max_openings_per_idea"]
    for item, limit in (("reel", "max_reels_per_week"), ("short", "max_shorts_per_week"),
                        ("tiktok-video", "max_tiktok_videos_per_week"), ("script", "max_new_ideas_per_week")):
        assert _cadence(item) == f"{LIMITS[limit]}/week", item


def test_the_winner_rule_uses_the_numbers_in_the_limits():
    rule = _section("Measuring")
    assert f"is {LIMITS['days_before_an_opening_is_read']} days old and has {LIMITS['min_views_per_opening']} views" in rule
    assert f"at least {LIMITS['winner_ratio_view_duration']} times" in rule
    assert f"{LIMITS['winner_ratio_views']} times its views" in rule
    fixes = _section("If it does not work")
    assert f"after {LIMITS['max_ideas_without_a_winner']} ideas" in fixes
    assert f"After {LIMITS['ideas_per_version_before_a_verdict']} ideas of each" in fixes


def test_the_functions_are_pinned_at_the_versions_that_ship_and_used_by_the_team():
    lock = yaml.safe_load((FOLDER / "functions.lock.yaml").read_text(encoding="utf-8"))
    assert lock["play"] == PLAY["id"] and lock["play_version"] == PLAY["version"]
    for name, version in lock["functions"].items():
        frontmatter = (SKILLS / "functions" / name / "SKILL.md").read_text(encoding="utf-8").split("---\n")[1]
        assert yaml.safe_load(frontmatter)["version"] == version, name
        assert any(name in role["skills"] for role in ROLES.values()), name
    assert all("ugc-video" in ROLES[role]["skills"] for role in ("orchestrator", "scout", "writer", "video-maker"))


def test_the_types_and_tools_of_the_function_reach_the_team():
    text = (SKILLS / "functions/ugc-video/SKILL.md").read_text(encoding="utf-8")
    table = re.findall(r"(?m)^\| `([\w-]+)` \| ([^|]+) \|", text.split("## Video types\n")[1].split("\n## ")[0])
    assert {name for name, _ in table} == set(re.findall(r"`([\w-]+)`", RULES.split("- The types (")[1].split(")")[0]))
    assert {tool for _, how in table for tool in re.findall(r"`([\w-]+)`", how)} <= set(ROLES["video-maker"]["skills"])


def test_the_example_shows_a_script_the_function_would_take():
    """Its openings differ only in the first three seconds, what proves something is a real clip, and nobody made up
    speaks as a customer or as the team."""
    text = (FOLDER / "example.md").read_text(encoding="utf-8")
    script = re.search(r"```md\n(# Script:.*?)```", text, re.DOTALL)[1]
    openings = re.findall(r"(?m)^\| [a-c], `([\w-]+)` \| (.*?) \| .*? \| (.*?) \| (.*?) \|$", script)
    assert LIMITS["min_openings_per_idea"] <= len(openings) <= LIMITS["max_openings_per_idea"]
    assert len({kind for kind, *_ in openings}) == len(openings)
    kinds = set(re.findall(r"(?m)^\| `([\w-]+)` \|", _section("Picking the idea").split("### The 2 or 3 openings\n")[1]))
    material = re.search(r"(?m)^Material: (.*)$", script)[1].split(", ")
    for kind, words, picture, spoken in openings:
        assert kind in kinds and picture in material and len(words.split()) <= 5
        assert kind != "proof-first" or picture.startswith("clip-")
        assert not re.search(r"(?i)\b(i|my|me|we|our|bought)\b", f"{words} {spoken}")
    seconds = int(re.search(r"about (\d+) s\n", script)[1])
    assert LIMITS["min_video_seconds"] <= seconds <= LIMITS["max_video_seconds"]
    assert f"beat 1, {LIMITS['opening_seconds']} s each" in script


def test_the_owner_can_choose_between_video_tools_that_exist():
    groups = {group["id"]: group for group in PLAY["integration_groups"]}
    group = groups["video-generation"]
    assert group["needed"] == "one" and set(group["integrations"]) <= integration_catalog().keys()
    record = yaml.safe_load((FOLDER / "example.md").read_text(encoding="utf-8").split("```yaml\n")[1].split("```")[0])
    assert record["integration_groups"] == PLAY["integration_groups"]
    assert set(group["integrations"]) <= set(record["integrations"])


@pytest.mark.parametrize("name", ["rules.md", "example.md"])
def test_links_lead_to_files_and_sections_that_exist(name):
    source = FOLDER / name
    for target, anchor in re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)", source.read_text(encoding="utf-8")):
        linked = (source.parent / target).resolve() if target else source
        assert linked.is_file(), target
        assert not anchor or anchor in _anchors(linked.read_text(encoding="utf-8")), f"{target}#{anchor}"
