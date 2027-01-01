"""Contracts of the ugc-video function: its types and recipes match, a writer could save every script as it stands, nobody
made up speaks as a customer, and every link leads to a file and a section that exist."""

import re
import sys
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[2] / "oma-bundle/skills"
FUNCTION = SKILLS / "functions/ugc-video"
GUIDE = SKILLS / "oma/oma-campaigns/references/generated-video.md"
sys.path.insert(0, str(SKILLS / "functions/product-video/scripts"))

from sv import storyboard as sb

PAGES = sorted(FUNCTION.rglob("*.md"))
RECIPES = {file.stem: file for file in sorted((FUNCTION / "references/types").glob("*.md"))}
SCRIPTED = [*RECIPES.values(), FUNCTION / "references/example.md"]
WORDS_A_SECOND = 2.5
CLOSING = 2  # seconds for the closing line
LABEL = 'label "AI presenter" from the first frame to the last'
# A made-up person has no life with the product, so no first person at all, and none of the ways round it.
FIRST_PERSON = re.compile(r"(?i)\b(i|i'm|i've|i'd|i'll|me|my|mine|myself|we|we're|we've|us|our|ours)\b")
CUSTOMER = re.compile(r"(?i)\b(bought|ordered|honest review|unbox\w*|changed (my|a|your) life|every day|obsessed|"
                      r"swear by|game.?changer|love (it|this)|confess\w*|tired of|customers? (say|love)s?|guaranteed)\b")


def read(path):
    return path.read_text(encoding="utf-8")


def types_table():
    return read(FUNCTION / "SKILL.md").split("## Video types\n")[1].split("\n## ")[0]


class Script:
    """One script as the writer saves it: the play's format, with the version and the spoken lines."""

    def __init__(self, text):
        self.text = text
        self.seconds = int(re.search(r"about (\d+) s\n", text)[1])
        self.material = [name.strip() for name in self.line("Material").split(",")]
        self.version = self.line("Version")
        self.beats = re.findall(r"(?m)^\| (\d+) \| (.*?) \| (.*?) \| (.*?) \|$", text)
        self.openings = re.findall(r"(?m)^\| ([a-c]), `(?:proof-first|question|mistake)` \| (.*?) \| (.*?) \| (.*?) \| (.*?) \|$", text)
        silent = re.search(r"(?m)^Spoken: nobody, each beat (\d+) s$", text)
        said = re.findall(r"(?m)^(\d+) \((\d+) s\): (.+)$", text)
        self.spoken = [(n, int(silent[1]), "") for n, *_ in self.beats] if silent else [(n, int(s), w) for n, s, w in said]

    def line(self, name):
        found = re.search(rf"(?m)^{name}: (.+)$", self.text)
        assert found, f"no {name} line"
        return found[1]


def scripts(path):
    return [Script(text) for text in re.findall(r"```md\n(# Script:.*?)```", read(path), re.DOTALL)]


def said_aloud(path):
    """Every line somebody says in a page: the scripts' beats and openings, and the lines inside a take's prompt."""
    lines = [words for script in scripts(path) for _, _, words in script.spoken]
    lines += [row[4] for script in scripts(path) for row in script.openings]
    return [line for line in lines + re.findall(r'Says, in a calm voice: "([^"]+)"', read(path)) if line and line != "..."]


def anchors(text):
    return {re.sub(r"[^\w\- ]", "", line.lstrip("# ").lower()).replace(" ", "-") for line in text.splitlines() if line.startswith("#")}


def test_every_type_has_a_recipe_and_every_recipe_a_type():
    table = types_table()
    assert "| Type | Source, made with | What happens | Needs | Not for |" in table
    types = re.findall(r"(?m)^\| `([\w-]+)` \| ([^|]+) \|", table)
    assert {name for name, _ in types} == set(RECIPES) and len(types) == len(RECIPES)
    assert all(re.search(r"\b(assets|clips|2d|3d)\b", source) for _, source in types)


@pytest.mark.parametrize("name", RECIPES)
def test_a_recipe_has_its_four_parts_and_a_script_of_its_own_type(name):
    text = read(RECIPES[name])
    assert [part for part in re.findall(r"(?m)^## (.+)$", text)] == ["Material", "Beats", "Variations", "Mistakes"]
    assert scripts(RECIPES[name])
    for script in scripts(RECIPES[name]):
        assert re.match(rf"# Script: [\w-]+, `ugc-video`, `{name}`, (Reel|Short), about \d+ s\n", script.text)


@pytest.mark.parametrize("path", SCRIPTED, ids=lambda path: path.stem)
def test_a_script_can_be_read_on_a_phone_and_shows_only_what_it_has(path):
    for script in scripts(path):
        for name in ("Point", "Facts", "Mood", "Use", "Closing"):
            script.line(name)
        assert 4 <= len(script.beats) <= 8
        rows = [(words, picture) for _, words, _, picture in script.beats] + [(row[1], row[3]) for row in script.openings]
        for words, picture in rows:
            assert len(words.replace("*", "")) <= 34, words
            assert any(name in picture for name in script.material), picture
        assert all(any(name in picture for _, picture in rows) for name in script.material), "a picture nobody sees"
        for words in [script.beats[0][1], *(row[1] for row in script.openings)]:
            assert len(words.split()) <= 5, words


@pytest.mark.parametrize("path", SCRIPTED, ids=lambda path: path.stem)
def test_every_spoken_line_fits_its_beat_and_the_beats_fill_the_film(path):
    for script in scripts(path):
        assert [n for n, *_ in script.spoken] == [n for n, *_ in script.beats]
        for _, seconds, words in script.spoken:
            assert len(words.split()) <= WORDS_A_SECOND * seconds, words
        opening = script.spoken[0][1]
        assert script.openings or path.stem != "example"
        assert opening == 3 and all(len(row[4].split()) <= WORDS_A_SECOND * opening for row in script.openings)
        assert 12 <= script.seconds <= 60
        assert abs(sum(seconds for _, seconds, _ in script.spoken) + CLOSING - script.seconds) <= 1


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.stem)
def test_nobody_made_up_speaks_as_a_customer_or_as_the_team(path):
    for line in said_aloud(path):
        assert not FIRST_PERSON.search(line) and not CUSTOMER.search(line), line
    for script in scripts(path):
        for words in [*(beat[1] for beat in script.beats), *(row[1] for row in script.openings), script.line("Closing")]:
            assert not FIRST_PERSON.search(words) and not CUSTOMER.search(words), words


@pytest.mark.parametrize("claim", ["I bought this in May.", "Honestly, it changed my life.", "I've had mine for a year.",
                                   "Used every day, still like new.", "Tired of cold coffee?", "Our team loves it."])
def test_the_claims_a_made_up_person_must_not_make_are_caught(claim):
    assert FIRST_PERSON.search(claim) or CUSTOMER.search(claim)


@pytest.mark.parametrize("path", SCRIPTED, ids=lambda path: path.stem)
def test_a_presenter_has_the_label_and_leaves_half_of_the_film_to_the_product(path):
    for script in scripts(path):
        faces = [int(seconds) for (_, _, _, picture), (_, seconds, _) in zip(script.beats, script.spoken, strict=True)
                 if "take-face-" in picture]
        if faces:
            assert script.version == f"presenter, {LABEL}" and sum(faces) <= script.seconds / 2
        else:
            assert script.version.startswith("hands, ")


def test_what_proves_something_is_real():
    """A test has no generated take at all, and the answer to a real question is proved by a real clip or photo."""
    for script in scripts(RECIPES["test"]):
        assert not [name for name in script.material if name.startswith("take-")]
    for name in ("answer", "reply"):
        for script in scripts(RECIPES[name]):
            assert re.match(r"(clip|photo)-", script.beats[1][3]), name


def test_the_words_only_film_can_be_made_with_the_product_scenes():
    """The function says when the ready-made scenes are enough. Its recipe for that passes their own check."""
    script, = scripts(RECIPES["moments"])
    kinds = iter(["closeup", "photo", "closeup"])
    scenes = []
    for (_, words, _, picture), (_, seconds, _) in zip(script.beats, script.spoken, strict=True):
        what = {"type": "clip", "clip": picture} if picture.startswith("take-") else {"type": next(kinds), "photo": picture}
        scenes.append({**what, "words": words, "seconds": seconds})
    line, site = script.line("Closing").split(" + ")
    photos = [name for name in script.material if name.startswith("photo-")]
    scenes.append({"type": "end", "photo": photos[0], "words": line, "more": site, "seconds": 2.6})
    board = sb.check({"format": "reel", "brand": "brand", "music": script.line("Mood"), "scenes": scenes}, photos, [])
    assert len(board.scenes) == len(script.beats) + 1


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.stem)
def test_links_lead_to_files_and_sections_that_exist(path):
    for target, anchor in re.findall(r"\]\((?!https?:)([^)#]*)(?:#([^)]+))?\)", read(path)):
        linked = (path.parent / target).resolve() if target else path
        assert linked.is_file(), target
        assert not anchor or anchor in anchors(read(linked)), f"{target}#{anchor}"


def test_tools_models_and_prices_stay_in_the_shared_guide():
    """They change often, so one page has them and this function leads to it."""
    names = re.compile(r"(?i)\b(seedance|kling|higgsfield|fal-ai|byte-?plus|openrouter|veo|wan ?\d)\b|[$€]\s?\d")
    for path in PAGES:
        assert not names.search(read(path)), path.name
    for path in (FUNCTION / "SKILL.md", FUNCTION / "references/takes.md"):
        assert GUIDE.name in read(path)
