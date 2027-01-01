"""Campaign roles' skill copies follow the shared bundle, and a bundle update brings the plays' functions."""

import json
from pathlib import Path

from hermes_cli.config import atomic_config_replace
from hermes_cli.oma_campaigns.source import read_mapping
from tests import oma_campaign_fixtures

bundle = oma_campaign_fixtures.bundle
ROOT = Path(__file__).resolve().parents[2]



def _skills(result):
    """The skill part of a refresh; re-rendered souls are reported apart under ``souls``."""
    return {key: result[key] for key in ("updated", "skipped")}

def _skill(path: Path, name: str, body: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Test skill.\n---\n\n{body}\n", encoding="utf-8")


def _installed(bundle, capsys):
    home, source, main = bundle
    assert main(["install", "demo"]) == 0, capsys.readouterr().err
    capsys.readouterr()
    lead = home / "profiles/demo__orchestrator/skills"
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Contents.\n")
    _skill(lead / "own-notes", "own-notes", "The role wrote this.")
    _skill(home / "oma-bundle/skills/category/shared", "shared", "Version 2.")
    return home, source, main, lead


def test_refresh_updates_managed_copies_and_keeps_role_made_skills(bundle, capsys):
    from agent.skill_selection import OMA_SKILL_INVENTORY
    from hermes_cli.oma_campaigns.sync import refresh_role_skills

    home, _, _, lead = _installed(bundle, capsys)
    inventory = (lead / OMA_SKILL_INVENTORY).read_bytes()

    assert _skills(refresh_role_skills(home)) == {"updated": {"demo": ["demo__orchestrator"]}, "skipped": {}}
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Version 2.\n")
    assert (lead / "own-notes/SKILL.md").read_text(encoding="utf-8").endswith("The role wrote this.\n")
    assert (lead / OMA_SKILL_INVENTORY).read_bytes() == inventory
    assert _skills(refresh_role_skills(home)) == {"updated": {}, "skipped": {}}


def test_refresh_leaves_a_copy_whose_skill_left_the_bundle(bundle, capsys):
    import shutil

    from hermes_cli.oma_campaigns.sync import refresh_role_skills

    home, _, _, lead = _installed(bundle, capsys)
    shutil.rmtree(home / "oma-bundle/skills/category/shared")
    assert _skills(refresh_role_skills(home)) == {"updated": {}, "skipped": {}}
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Contents.\n")


def test_refresh_skips_a_busy_campaign(bundle, capsys):
    from hermes_cli.oma_campaigns.install import _install_lock
    from hermes_cli.oma_campaigns.sync import refresh_role_skills

    home, source, _, lead = _installed(bundle, capsys)
    with _install_lock(source / "campaigns/demo/config.yaml"):
        result = refresh_role_skills(home)
    assert result["updated"] == {} and "demo" in result["skipped"]
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Contents.\n")


def test_refresh_skills_command_is_for_the_default_agent(bundle, capsys, monkeypatch):
    home, _, main, lead = _installed(bundle, capsys)
    assert main(["refresh-skills", "demo"]) == 0
    assert json.loads(capsys.readouterr().out)["updated"] == {"demo": ["demo__orchestrator"]}
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Version 2.\n")

    monkeypatch.setenv("HERMES_HOME", str(home / "profiles/demo__orchestrator"))
    assert main(["refresh-skills"]) == 1
    assert "Only the default agent" in capsys.readouterr().err


def test_resume_refreshes_role_skills(bundle, capsys):
    _, source, main, lead = _installed(bundle, capsys)
    config = source / "campaigns/demo/config.yaml"
    atomic_config_replace(config, {**read_mapping(config), "model": "provider/test-model"})
    assert main(["lifecycle", "demo", "resumed"]) == 0, capsys.readouterr().err
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Version 2.\n")
    assert (lead / "own-notes/SKILL.md").is_file()


def test_a_role_saves_lessons_where_a_refresh_keeps_them(bundle, capsys, monkeypatch):
    """A role can't write a lesson into OMA's copy, which the next start replaces: it is told to keep its own skill."""
    from hermes_cli.oma_campaigns.sync import refresh_role_skills
    from tools.skill_manager_tool import skill_manage

    home, _, _, lead = _installed(bundle, capsys)
    monkeypatch.setenv("HERMES_HOME", str(lead.parent))
    lesson = {"old_string": "Contents.", "new_string": "Contents. Post before 9:00."}
    for refused in (skill_manage("patch", "shared", **lesson),
                    skill_manage("write_file", "shared", file_path="references/lessons.md", file_content="Post early."),
                    skill_manage("", "shared", operations=[{"action": "patch", **lesson}])):
        answer = json.loads(refused)
        assert answer["success"] is False and "shared-notes" in answer["error"], answer
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Contents.\n")

    made = json.loads(skill_manage("create", "shared-notes", content=(
        "---\nname: shared-notes\ndescription: What we learned.\n---\n\nPost before 9:00.\n")))
    assert made["success"], made
    kept = json.loads(skill_manage("patch", "shared-notes", old_string="9:00", new_string="8:00"))
    assert kept["success"], kept
    monkeypatch.setenv("HERMES_HOME", str(home))
    assert _skills(refresh_role_skills(home))["updated"] == {"demo": ["demo__orchestrator"]}
    assert "Post before 8:00." in (lead / "shared-notes/SKILL.md").read_text(encoding="utf-8")


def test_the_main_agent_still_changes_its_skills(tmp_path, monkeypatch):
    from agent.skill_selection import OMA_SKILL_INVENTORY
    from tools.skill_manager_tool import skill_manage

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    _skill(tmp_path / "skills/shared", "shared", "Contents.")
    (tmp_path / "skills" / OMA_SKILL_INVENTORY).write_text('{"owned": {"shared": "shared"}, "pruned": []}', encoding="utf-8")
    changed = json.loads(skill_manage("patch", "shared", old_string="Contents.", new_string="Ours."))
    assert changed["success"], changed


def test_oma_update_refreshes_role_skills(bundle, capsys):
    from hermes_cli.oma_campaigns.standalone import seed_standalone_agents

    home, _, _, lead = _installed(bundle, capsys)
    result = seed_standalone_agents(home, install_dir=ROOT)
    assert _skills(result["role_skills"]) == {"updated": {"demo": ["demo__orchestrator"]}, "skipped": {}}
    # The update also renders the role souls again, so they carry the update's fixed sections.
    assert "demo__orchestrator" in result["role_skills"]["souls"]["demo"]
    assert (lead / "shared/SKILL.md").read_text(encoding="utf-8").endswith("Version 2.\n")


def test_bundle_update_adds_and_refreshes_function_skills(tmp_path):
    from hermes_cli.oma_campaigns.bundle import seed_bundle

    source, home = tmp_path / "source", tmp_path / "home"
    _skill(source / "skills/functions/answer-write", "answer-write", "Version 1.")
    _skill(source / "skills/functions/intent-check", "intent-check", "Shipped.")
    home.mkdir()
    # A bundle from before the functions shipped, with an operator's own skill named intent-check.
    _skill(home / "oma-bundle/skills/mine/intent-check", "intent-check", "The operator's.")
    functions = home / "oma-bundle/skills/functions"

    seed_bundle(source, home)
    assert (functions / "answer-write/SKILL.md").read_text(encoding="utf-8").endswith("Version 1.\n")
    assert not (functions / "intent-check").exists()  # Two skills with one name would not resolve.

    _skill(source / "skills/functions/answer-write", "answer-write", "Version 2.")
    seed_bundle(source, home)
    assert (functions / "answer-write/SKILL.md").read_text(encoding="utf-8").endswith("Version 2.\n")
    assert (home / "oma-bundle/skills/mine/intent-check/SKILL.md").read_text(encoding="utf-8").endswith("The operator's.\n")


def _team_with_an_old_function(bundle, capsys):
    """An installed team lead that has service-video; then an update brings product-video."""
    home, source, main = bundle
    functions = home / "oma-bundle/skills/functions"
    _skill(functions / "service-video", "service-video", "Old.")
    record = source / "agents/demo__orchestrator/config.yaml"
    atomic_config_replace(record, {**read_mapping(record), "oma_skills": ["service-video", "shared"]})
    assert main(["install", "demo"]) == 0, capsys.readouterr().err
    capsys.readouterr()
    _skill(functions / "product-video", "product-video", "New.")
    return home, record, home / "profiles/demo__orchestrator/skills"


def test_a_running_team_gets_the_new_name_of_a_function_it_has(bundle, capsys):
    """OMA's guides name only the new function. The old one stays for cards and saved commands that still use it."""
    from hermes_cli.oma_campaigns.sync import main as sync_main, refresh_role_skills

    home, record, lead = _team_with_an_old_function(bundle, capsys)
    others = {path: path.read_bytes() for path in record.parent.parent.glob("*/config.yaml") if path != record}
    before = read_mapping(record)

    assert _skills(refresh_role_skills(home)) == {"updated": {"demo": ["demo__orchestrator"]}, "skipped": {}}
    assert (lead / "product-video/SKILL.md").read_text(encoding="utf-8").endswith("New.\n")
    assert (lead / "service-video/SKILL.md").read_text(encoding="utf-8").endswith("Old.\n")
    after = read_mapping(record)
    assert after == {**before, "oma_skills": [*before["oma_skills"], "product-video"]}
    assert others == {path: path.read_bytes() for path in others}
    assert [path.parents[1].name for path in home.glob("profiles/*/skills/product-video")] == ["demo__orchestrator"]

    assert _skills(refresh_role_skills(home)) == {"updated": {}, "skipped": {}}
    assert sync_main(["demo"]) == 0, capsys.readouterr().err
    assert read_mapping(record)["oma_skills"] == after["oma_skills"]
    assert (lead / "product-video/SKILL.md").is_file() and (lead / "service-video/SKILL.md").is_file()


def test_a_skill_the_role_made_under_the_new_name_stays_the_roles(bundle, capsys):
    from hermes_cli.oma_campaigns.sync import refresh_role_skills

    home, record, lead = _team_with_an_old_function(bundle, capsys)
    _skill(lead / "product-video", "product-video", "The role wrote this.")
    refresh_role_skills(home)
    assert (lead / "product-video/SKILL.md").read_text(encoding="utf-8").endswith("The role wrote this.\n")
    assert "product-video" not in read_mapping(record)["oma_skills"]


def test_a_plan_from_before_the_rename_installs_with_the_new_function(bundle, capsys):
    """A new OMA never shipped the old folder, so the old name in a saved plan can't be found there."""
    home, source, main = bundle
    _skill(home / "oma-bundle/skills/functions/product-video", "product-video", "New.")
    record = source / "agents/demo__orchestrator/config.yaml"
    atomic_config_replace(record, {**read_mapping(record), "oma_skills": ["physical-product-video", "service-video"]})
    assert main(["install", "demo"]) == 0, capsys.readouterr().err
    lead = home / "profiles/demo__orchestrator/skills"
    assert (lead / "product-video/SKILL.md").is_file() and not (lead / "service-video").exists()


def test_a_record_with_a_broken_skill_list_does_not_stop_the_refresh(bundle, capsys):
    from hermes_cli.oma_campaigns.sync import refresh_agent_skills

    home, record, lead = _team_with_an_old_function(bundle, capsys)
    broken = {**read_mapping(record), "oma_skills": [{"name": "shared"}, "service-video"]}
    atomic_config_replace(record, broken)
    assert refresh_agent_skills(home, ["demo__orchestrator"]) == ["demo__orchestrator"]
    assert (lead / "product-video/SKILL.md").is_file() and read_mapping(record) == broken


def test_a_new_name_with_two_packages_leaves_the_team_on_the_old_function(bundle, capsys):
    """An operator's own product-video makes the name ambiguous: the sync must still work with the old one."""
    from hermes_cli.oma_campaigns.sync import main as sync_main, refresh_role_skills

    home, record, lead = _team_with_an_old_function(bundle, capsys)
    _skill(home / "oma-bundle/skills/mine/product-video", "product-video", "The operator's.")
    refresh_role_skills(home)
    assert sync_main(["demo"]) == 0, capsys.readouterr().err
    assert "product-video" not in read_mapping(record)["oma_skills"] and not (lead / "product-video").exists()
    assert (lead / "service-video/SKILL.md").is_file()
