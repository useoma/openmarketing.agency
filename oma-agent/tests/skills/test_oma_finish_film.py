"""Behaviour contracts of ``finish_film.py``: a video tool's whole film becomes a post, and keeps its own sound."""

import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")

SCRIPT = Path(__file__).resolve().parents[2] / "oma-bundle/skills/functions/product-video/scripts/finish_film.py"
RATE = 48000
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def _film(path, colour, pitch, seconds, size="180x320"):
    """A film as a video tool gives it: small, 24 frames a second, with its own sound."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s={size}:r=24:d={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency={pitch}:sample_rate=48000:duration={seconds}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True, timeout=60)


@pytest.fixture
def work(tmp_path):
    _film(tmp_path / "film.mp4", "red", 330, 6)
    _film(tmp_path / "other.mp4", "blue", 880, 3)
    end = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    end.paste((255, 255, 255, 255), (0, 900, 1080, 1100))
    end.save(tmp_path / "end.png")
    return tmp_path


def _finish(work, *args, small=True, env=None):
    """The films of these tests are small, so they are finished as tests."""
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "out.mp4", *args, *(["--test"] if small else [])], cwd=work, check=False, capture_output=True, text=True, timeout=170,
                          env={**os.environ, **(env or {})})


def _pixel(work, second, y=300):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(work / "out.mp4"), "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                         check=True, capture_output=True).stdout
    return "red green blue".split()[int(np.argmax(frame))] if (frame := np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3)[y, 540]).min() < 150 else "white"


def _pitch(work, start, end):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(work / "out.mp4"), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], check=True, capture_output=True).stdout
    part = np.frombuffer(raw, np.float32)[int(start * RATE):int(end * RATE)]
    return round(np.argmax(np.abs(np.fft.rfft(part * np.hanning(len(part))))) * RATE / len(part), -1)


def test_the_film_gets_the_size_of_a_post_and_the_ending_and_keeps_its_sound(work):
    run = _finish(work, "film.mp4", "--end", "end.png@4", "--cover", "1")
    assert run.returncode == 0, run.stderr
    about = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate:format=duration", "-of", "json",
                                       str(work / "out.mp4")], check=True, capture_output=True, text=True).stdout)
    picture = next(stream for stream in about["streams"] if stream["codec_type"] == "video")
    assert (picture["width"], picture["height"], picture["avg_frame_rate"]) == (1080, 1920, "30/1")
    assert abs(float(about["format"]["duration"]) - 6) < 0.1 and "LUFS" in run.stdout
    assert _pixel(work, 2, 1000) == "red" and _pixel(work, 5, 1000) == "white" and _pixel(work, 5) == "red"
    assert _pitch(work, 1, 5) == 330
    assert Image.open(work / "cover.jpg").size == (1080, 1920)


def test_another_opening_comes_with_its_own_sound_and_a_patch_changes_only_the_picture(work):
    run = _finish(work, "other.mp4", "film.mp4@3-", "--patch", "other.mp4@0-1=4")
    assert run.returncode == 0, run.stderr
    assert [_pixel(work, second) for second in (1, 2.9, 3.1, 3.9, 4.1, 4.9, 5.1)] == ["blue", "blue", "red", "red", "blue", "blue", "red"]
    assert _pitch(work, 0.5, 2.5) == 880 and _pitch(work, 3.5, 5.5) == 330


def _brand(work, logo="#171717", url="https://www.lamplight.example/"):
    """A brand record with a logo of one colour, or with none."""
    folder = work / "brand"
    (folder / "logos").mkdir(parents=True)
    if logo:
        picture = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
        for left in (100, 250, 400):  # three letters: a full block would count as a tile, which stands on the brand's paper
            picture.paste(logo, (left, 50, left + 90, 150))
        picture.save(folder / "logos/wordmark.png")
    (folder / "config.yaml").write_text(json.dumps({"name": "Lamplight", "website": {"url": url}, "palette": {"accent": "#2255ff", "ink": "#101010", "paper": "#ffffff"},
                                                    "logos": {"wordmark": "logos/wordmark.png"} if logo else {}}), encoding="utf-8")


def _frame(work, second):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(work / "out.mp4"), "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1920, 1080, 3).astype(int)


@pytest.mark.parametrize("logo", ["#171717", None])  # without a logo file the name stands in letters
def test_the_brand_is_on_the_film_and_on_a_card_after_it(work, logo):
    _brand(work, logo)
    run = _finish(work, "film.mp4", "--brand", "brand", "--line", "Join the club")
    assert run.returncode == 0, run.stderr
    assert "lamplight.example" in run.stdout and "www." not in run.stdout and ("name in letters" in run.stdout) == (logo is None)
    for second in (0, 0.5, 0.9):
        frame = _frame(work, second)
        assert np.abs(frame - frame[1500, 540]).max() < 12, "the first second has no logo"
    for second in (1.5, 3, 5.8):
        frame = _frame(work, second)
        changed = np.argwhere(np.abs(frame - frame[1500, 540]).sum(2) > 90)
        assert len(changed) and changed[:, 1].min() > 800 and changed[:, 0].max() < 400, "the small logo stands at the top right only"
    ending = _frame(work, 7.2)
    assert np.abs(ending[300:600] - _frame(work, 3)[1500, 540]).max() < 12, "the last shot stays in sight"
    ground = ending[1700, 100]
    assert np.abs(ground - ending[400, 540]).sum() > 150, "under it is the brand's ground"
    words = np.argwhere(np.abs(ending[1080:] - ground).sum(2) > 300)[:, 0] + 1080
    assert len(words) and words.max() < 1520, "with the logo and the words, above the channel's own caption"
    assert _pitch(work, 1, 5) == 330


def test_the_small_logo_can_be_left_out_and_the_card_stays(work):
    _brand(work)
    run = _finish(work, "film.mp4", "--brand", "brand", "--watermark", "off", "--card", "1")
    assert run.returncode == 0, run.stderr
    film, card = _frame(work, 3), _frame(work, 7.2)
    assert np.abs(film - film[1500, 540]).max() < 12 and card[100, 100].argmax() == 2


def test_the_small_logo_goes_under_words_at_the_top_and_the_label_stays_to_the_last_frame(work):
    _brand(work)
    label = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    label.paste((255, 255, 255, 255), (40, 372, 300, 436))
    label.save(work / "label.png")
    run = _finish(work, "film.mp4", "--brand", "brand", "--watermark", "low", "--over", "label.png", "--card", "1")
    assert run.returncode == 0, run.stderr
    film, card = _frame(work, 3), _frame(work, 7.7)
    assert film[400, 100].min() > 200 and card[400, 100].min() > 200 and card[100, 100].min() < 90
    logo = np.argwhere(np.abs(film[:, 700:] - film[1500, 540]).sum(2) > 90)
    assert len(logo) and logo[:, 0].min() > 350


def test_a_film_too_small_for_a_post_is_named(work):
    _film(work / "sharp.mp4", "red", 330, 2, "720x1280")
    refused = _finish(work, "film.mp4@0-1", small=False)
    assert refused.returncode == 2 and "film.mp4 is 180 x 320: only for a test" in refused.stderr and not (work / "out.mp4").exists()
    asked = _finish(work, "film.mp4@0-1")
    assert asked.returncode == 0 and "TEST film.mp4 is 180 x 320" in asked.stdout
    sharp = _finish(work, "sharp.mp4", small=False)
    assert sharp.returncode == 0 and "TEST" not in sharp.stdout, sharp.stderr


@pytest.mark.parametrize("logo", ["#171717", "#e02020"])  # one that may take any ink, and one that keeps its colour
def test_each_account_gets_a_card_of_its_own_with_a_logo_that_can_be_seen(work, logo):
    _brand(work, logo)
    cards = []
    for kind in ("1", "2", "3", "film"):
        run = _finish(work, "film.mp4@0-1", "--brand", "brand", "--card", kind)
        assert run.returncode == 0, run.stderr
        cards.append(_frame(work, 2.2))
        middle = cards[-1][700:1100, 200:880] if kind != "film" else cards[-1][1110:1400, 200:880]
        assert np.abs(middle - cards[-1][500 if kind != "film" else 1700, 100]).sum(2).max() > 250
    for one, two in itertools.combinations(range(4), 2):
        assert np.abs(cards[one] - cards[two]).sum(2).max() > 100


def test_the_card_of_a_short_film_that_ends_quietly_is_not_silent(work):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(work / "film.mp4"), "-t", "5", "-af", "afade=t=out:st=4.2:d=0.6", "-c:v", "copy", str(work / "fades.mp4")], check=True)
    _brand(work)
    run = _finish(work, "fades.mp4", "--brand", "brand")
    assert run.returncode == 0, run.stderr
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(work / "out.mp4"), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], check=True, capture_output=True).stdout
    sound = np.frombuffer(raw, np.float32)[round(5.05 * RATE):round(6.7 * RATE)]
    tenths = [20 * np.log10(np.sqrt(np.mean(part ** 2)) + 1e-9) for part in np.array_split(sound, 16)]
    assert -50 < min(tenths) and max(tenths) < -20, "heard, and far under the film"


def test_only_the_small_logo_is_added_when_the_film_ends_on_the_tools_own_card(work):
    _brand(work)
    run = _finish(work, "film.mp4", "--brand", "brand", "--card", "0@4")
    assert run.returncode == 0, run.stderr
    assert "6.00 s" in run.stdout
    own = _frame(work, 5)
    assert np.abs(own - own[1500, 540]).max() < 12, "no second logo on the tool's own card"
    frame = _frame(work, 3.8)
    logo = np.argwhere(np.abs(frame - frame[1500, 540]).sum(2) > 90)
    assert len(logo) and logo[:, 1].min() > 800 and logo[:, 0].max() < 400


def _refs(work, *args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT.with_name("brand_refs.py")), "refs", *args], cwd=work, check=False, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("photos", [1, 2, 5])
def test_the_brand_and_the_photos_become_references_for_the_tool(work, photos):
    _brand(work)
    colours = ["#ff0000", "#00ff00", "#ffff00", "#ff00ff", "#00ffff"][:photos]
    names = [f"photo-{n}.png" for n in range(photos)]
    for name, colour in zip(names, colours, strict=True):
        Image.new("RGB", (900, 700), colour).save(work / name)
    run = _refs(work, "--brand", "brand", "--line", "Join the club", *(word for name in names for word in ("--photo", name)))
    assert run.returncode == 0, run.stderr
    assert all(name in run.stdout for name in names) and "lamplight.example" in run.stdout
    card, sheet = Image.open(work / "refs/card.png"), Image.open(work / "refs/sheet.png")
    assert card.size == sheet.size == (1080, 1920) and Image.open(work / "refs/logo.png").size == (1080, 540)
    seen = {f"#{r:02x}{g:02x}{b:02x}": count for count, (r, g, b) in sheet.getcolors(1080 * 1920)}
    assert all(seen[colour] > 256 * 256 for colour in colours), "each photo is large enough to copy"
    assert sheet.getpixel((2, 2)) == (0, 0, 0)


def test_references_need_a_brand_record_and_readable_photos(work):
    _brand(work)
    (work / "broken.png").write_text("no picture", encoding="utf-8")
    for args, says in ((["--brand", "nowhere"], "no brand record"), (["--brand", "brand", "--photo", "broken.png"], "can't be read as a picture"),
                       (["--brand", "brand", *["--photo", "end.png"] * 9], "at most 8")):
        run = _refs(work, *args)
        assert run.returncode == 2 and says in run.stderr and not (work / "refs").exists(), run.stderr


def test_a_record_without_an_address_and_a_second_ending_are_refused(work):
    _brand(work, url="")
    for args, says in ((["--brand", "brand"], "no website url"), (["--brand", "nowhere"], "no brand record"), (["--brand", "brand", "--end", "end.png@4"], "give one of them"),
                       (["--line", "Join the club"], "belong to --brand"), (["--words", "words.json"], "belong to --brand"), (["--brand", "brand", "--card", "0"], "0@SECOND"),
                       (["--brand", "brand", "--card", "0@9"], "runs 6.00 s")):
        run = _finish(work, "film.mp4", *args)
        assert run.returncode == 2 and says in run.stderr and not (work / "out.mp4").exists(), run.stderr


@pytest.mark.parametrize("seconds", ["2.5", "1"])  # the second one is shorter than the track's fade
def test_a_track_takes_the_place_of_a_sound_that_failed(work, seconds):
    run = _finish(work, f"film.mp4@0-{seconds}", "--track", "other.mp4@0.2")
    assert run.returncode == 0, run.stderr
    assert _pitch(work, 0.2, 0.8) == 880


def test_a_track_under_the_film_leaves_its_own_sound_in_front(work):
    run = _finish(work, "film.mp4@0-2.5", "--under", "other.mp4")
    assert run.returncode == 0, run.stderr
    assert _pitch(work, 0.2, 1.2) == 330
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(work / "out.mp4"), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], check=True, capture_output=True).stdout
    found = np.abs(np.fft.rfft(np.frombuffer(raw, np.float32)[:RATE] * np.hanning(RATE)))
    assert 8 < 20 * np.log10(found[320:340].max() / found[870:890].max()) < 16
    both = _finish(work, "film.mp4", "--under", "other.mp4", "--track", "other.mp4")
    assert both.returncode == 2 and "give one of them" in both.stderr


@pytest.mark.parametrize(("args", "says"), [
    (["film.mp4@2-9"], "runs from 0 to 6"), (["wide.mp4"], "not 9:16"), (["mute.mp4"], "sound on"), (["film.mp4", "--end", "end.png"], "from which second"),
    (["film.mp4", "--end", "end.png@5.5"], "at least a second"), (["film.mp4", "--over", "small.png"], "has to be 1080 x 1920"),
    (["film.mp4", "--patch", "other.mp4=4"], "don't fit"), (["film.mp4", "--track", "other.mp4"], "shorter than the film"), (["film.mp4", "--cover", "7"], "runs 6.00 s"),
])
def test_what_does_not_fit_is_named_and_nothing_is_written(work, args, says):
    _film(work / "wide.mp4", "red", 330, 2, "320x180")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(work / "film.mp4"), "-an", "-c:v", "copy", str(work / "mute.mp4")], check=True)
    Image.new("RGBA", (400, 100)).save(work / "small.png")
    run = _finish(work, *args)
    assert run.returncode == 2 and says in run.stderr and not (work / "out.mp4").exists(), run.stderr


# ---------------------------------------------------------------------------------------------- the words on screen


@pytest.fixture
def staged(work):
    """A film with a green subject on a pale wall, which walks from the right half to the left one at second 3, and a stand-in
    for the cut-out model that takes what is green for the subject."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xE8E4DC:s=180x320:r=24:d=6", "-f", "lavfi", "-i",
                    "sine=frequency=330:sample_rate=48000:duration=6", "-vf",
                    "drawbox=x=90:y=30:w=90:h=290:color=0x00B000:t=fill:enable='lt(t,3)',drawbox=x=0:y=30:w=90:h=290:color=0x00B000:t=fill:enable='gte(t,3)'",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(work / "stage.mp4")], check=True, timeout=60)
    _brand(work)
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import film
        cache = work / "cache"
        home = cache / f"tools-{film.hashlib.sha256(json.dumps(film.packages(), indent=1).encode()).hexdigest()[:12]}"
        (home / "node_modules").mkdir(parents=True)
        model = cache / "models" / f"isnet-general-use-{film.MODEL[1][:8]}.onnx"
    finally:
        sys.path.remove(str(SCRIPT.parent))
    model.parent.mkdir()
    model.write_bytes(b"a stand-in")
    (work / "bin").mkdir()
    node = work / "bin/node"
    node.write_text(f"#!{sys.executable}\n" + """import sys
import numpy as np
files = sys.argv[3:]
for source, target in zip(files[::2], files[1::2]):
    seen = np.fromfile(source, np.uint8).reshape(-1, 3).astype(int)
    np.where(seen[:, 1] - seen[:, 0] > 60, 255, 0).astype(np.uint8).tofile(target)
""", encoding="utf-8")
    node.chmod(0o755)
    return work, {"PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}", "SOCIAL_VIDEO_CACHE": str(cache)}


def _words(staged, lines, *args):
    work, env = staged
    (work / "words.json").write_text(json.dumps(lines), encoding="utf-8")
    return _finish(work, "stage.mp4", "--brand", "brand", "--words", "words.json", *args, env=env)


def _changed(work, second, plain):
    """Where the finished film differs from the same film without words: (rows, columns)."""
    return np.argwhere(np.abs(_frame(work, second) - plain).sum(2) > 60)


@pytest.mark.platforms("posix")
def test_each_line_stands_beside_the_subject_wherever_it_is(staged):
    work, env = staged
    assert _finish(work, "stage.mp4", "--brand", "brand", env=env).returncode == 0
    before, after = _frame(work, 2), _frame(work, 4.5)
    run = _words(staged, [{"text": "Your *evening* starts", "from": 0.5, "to": 2.8, "look": "title"}, {"text": "Rs. 4,000", "from": 3.5, "to": 5.5, "look": "tag"}])
    assert run.returncode == 0, run.stderr
    first, second = _changed(work, 2, before), _changed(work, 4.5, after)
    assert len(first) > 2000 and first[:, 1].max() < 540, "left of the subject"
    assert len(second) > 2000 and second[:, 1].min() > 540, "and right of it, once it has moved"
    for spot in (first, second):
        assert spot[:, 0].min() >= 250 and spot[:, 0].max() < 1520, "clear of the channel's own bar and caption"
    assert not len(_changed(work, 0.2, _frame(work, 0.1))) and "WARN" not in run.stdout
    assert Image.open(work / "words-1.jpg").size == (1080, 1920) and (work / "words-2.jpg").is_file()
    (work / "words-mine.jpg").write_bytes(b"x")
    assert _finish(work, "stage.mp4", "--brand", "brand", env=env).returncode == 0
    assert [file.name for file in work.glob("words-*.jpg")] == ["words-mine.jpg"], "no frames of words that the film no longer has"


@pytest.mark.platforms("posix")
def test_a_font_that_does_not_open_gives_way_to_a_plain_one(staged):
    work, _ = staged
    record = json.loads((work / "brand/config.yaml").read_text(encoding="utf-8"))
    (work / "brand/own.woff2").write_bytes(b"no font")
    (work / "brand/config.yaml").write_text(json.dumps({**record, "fonts": ["own.woff2"]}), encoding="utf-8")
    run = _words(staged, [{"text": "Dry all night", "from": 0.5, "to": 2.8}])
    assert run.returncode == 0, run.stderr


@pytest.mark.platforms("posix")
def test_a_line_that_would_stand_on_the_subject_is_refused_with_the_seconds_that_fit(staged):
    work, _ = staged
    run = _words(staged, [{"text": "Dry all night", "from": 0.5, "to": 2.8, "place": "right"}])
    assert run.returncode == 2 and "no free place on the right" in run.stderr, run.stderr
    other = {"text": "Rs. 4,000", "from": 0, "to": 1.2, "look": "caption"}
    run = _words(staged, [other, {"text": "Dry night", "from": 1.5, "to": 5, "look": "title"}])
    assert run.returncode == 2 and '"Dry night" (1.5 to 5 s) has no free place' in run.stderr, run.stderr
    assert not (work / "out.mp4").exists() and not (work / "words-1.jpg").exists()
    start, end = map(float, re.search(r"It fits from ([\d.]+) to ([\d.]+) s", run.stderr).groups())
    assert start >= 1.2 and (end <= 3 or start >= 3), "on one side of the move, and not while the other line is shown"
    run = _words(staged, [other, {"text": "Dry night", "from": start, "to": end, "look": "title"}])
    assert run.returncode == 0, run.stderr


@pytest.mark.platforms("posix")
def test_a_line_keeps_clear_of_the_label_and_a_drawn_one_is_placed_like_the_others(staged):
    work, env = staged
    label = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    label.paste((0, 0, 0, 255), (40, 260, 500, 900))
    label.save(work / "label.png")
    label.resize((400, 100)).save(work / "small.png")
    for wrong, says in (("small.png", "has to be 1080 x 1920"), ("nowhere.png", "can't be read")):
        run = _words(staged, [{"text": "Dry", "from": 0.5, "to": 2.8}], "--over", wrong)
        assert run.returncode == 2 and says in run.stderr and "Traceback" not in run.stderr, run.stderr
    drawn = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    drawn.paste((200, 0, 0, 255), (700, 100, 1000, 200))
    drawn.save(work / "w1.png")
    assert _finish(work, "stage.mp4", "--brand", "brand", "--over", "label.png", env=env).returncode == 0
    plain = _frame(work, 2)
    run = _words(staged, [{"text": "\u0928\u092e\u0938\u094d\u0924\u0947", "picture": "w1.png", "from": 0.5, "to": 2.8}], "--over", "label.png")
    assert run.returncode == 0, run.stderr
    spot = _changed(work, 2, plain)
    assert len(spot) > 20000 and spot[:, 0].min() > 900 and spot[:, 1].max() < 540


@pytest.mark.parametrize(("line", "says"), [
    ({"text": "Bordeaux velvet corset midi", "from": 1, "to": 2}, "too short to read"), ({"text": "Dry", "from": 5, "to": 9}, "not inside the film"),
    ({"text": "Dry", "from": 1, "to": 3, "look": "huge"}, "title, line, tag, caption"), ({"text": "Dry", "from": 1, "to": 3, "x": 40}, '"x" is not known'),
    ({"text": "Dry", "from": 1, "to": 3, "look": ["title"]}, "title, line, tag, caption"), ({"text": "Dry", "from": 1, "to": 3, "place": ["left"]}, "left, right, top, bottom"),
    ({"from": 1, "to": 3}, '"text" is missing'), ({"text": "Dry", "from": "1", "to": 3}, "are seconds"), ({"text": "*Dry all* night", "from": 1, "to": 4}, "one single word"),
    ({"text": "Dry", "from": 1, "to": 3, "picture": "nowhere.png"}, "can't be read"),
])
def test_a_line_that_is_wrong_is_named_before_any_tool_is_installed(work, line, says):
    _brand(work)
    (work / "look").mkdir()
    (work / "look/look.json").write_text(json.dumps({"type": {"set": "editorial"}}), encoding="utf-8")
    (work / "words.json").write_text(json.dumps([line]), encoding="utf-8")
    run = _finish(work, "film.mp4", "--brand", "brand", "--look", "look", "--words", "words.json", env={"SOCIAL_VIDEO_CACHE": str(work / "cache")})
    assert run.returncode == 2 and "line 1: " in run.stderr and says in run.stderr and not (work / "out.mp4").exists(), run.stderr
    assert not (work / "cache").exists(), "nothing was installed for it"


@pytest.mark.parametrize(("text", "count", "rows"), [
    ("Rs. 4,000 \u00b7 XS to XL", 1, ["Rs. 4,000 \u00b7 XS to XL"]), ("Rs. 4,000 \u00b7 XS to XL", 2, ["Rs. 4,000", "XS to XL"]),
    ("Rs. 4,000 \u00b7 XS to XL", 3, None), ("Bordeaux Velvet Corset Midi", 2, ["Bordeaux Velvet", "Corset Midi"]),
])
def test_a_price_stays_in_one_row_and_rows_are_even(text, count, rows):
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import words
    finally:
        sys.path.remove(str(SCRIPT.parent))
    found = words.rows_of(words.units(text), count, words.face_of(None, 60, 700))[1]
    assert found == rows if rows else found[0] == "Rs. 4,000" and len(found) == count and all(found), found


def test_the_small_logo_of_one_colour_is_white_and_one_with_more_keeps_them(tmp_path):
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import brand, branding
    finally:
        sys.path.remove(str(SCRIPT.parent))
    for name, colours in (("one", ["#bc4043"] * 2), ("two", ["#bc4043", "#2255ff"])):
        work = tmp_path / name
        work.mkdir()
        _brand(work)
        logo = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
        for left, colour in zip((100, 400), colours, strict=True):
            logo.paste(colour, (left, 50, left + 90, 150))
        logo.save(work / "brand/logos/wordmark.png")
        mark = np.asarray(branding.watermark(brand.load(work / "brand"))).astype(int)
        place = np.argwhere(mark[..., 3] > 0)
        (top, left), (bottom, right) = place.min(0) + 16, place.max(0) - 15
        shown = mark[top:bottom, left:right]
        solid = shown[shown[..., 3] == 255][:, :3]
        assert len(solid) and (solid.min() > 240) == (name == "one")


@pytest.mark.parametrize("colours", [("#ffffff", "#ffffff"), ("#7a3be8", "#5146e5"), ("#f5b83d", "#ffe9a8"), ("#101010", "#303a50"), ("#101010", "#ffffff")])
def test_the_small_logo_can_be_read_on_any_picture(tmp_path, colours):
    """A violet logo was lost on a brown wall, and a white one on a white page."""
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import brand, branding
    finally:
        sys.path.remove(str(SCRIPT.parent))
    _brand(tmp_path)
    logo = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    for number, colour in enumerate(colours):
        logo.paste(colour, (100 + 250 * number, 50, 250 + 250 * number, 150))
    logo.save(tmp_path / "brand/logos/wordmark.png")
    mark = branding.watermark(brand.load(tmp_path / "brand"))
    left, top, right, _ = mark.getbbox()
    assert right <= 1080 - 48 and top == 250
    solid = np.asarray(mark.getchannel("A")) == 255
    for wall in ("#ffffff", "#85776b", "#7a5af8", "#101010"):
        film = Image.new("RGBA", mark.size, wall)
        film.alpha_composite(mark)
        plate = "#%02x%02x%02x" % film.getpixel((left + 30, top + 5))[:3]
        letters = ["#%02x%02x%02x" % tuple(p) for p in np.asarray(film)[solid][:, :3]]
        assert letters and sum(brand.contrast(p, plate) >= 3 for p in letters) >= 0.9 * len(letters), (wall, plate)


def test_the_ending_over_the_last_shot_stays_above_the_channels_caption_with_a_tall_logo(tmp_path):
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import brand, branding
    finally:
        sys.path.remove(str(SCRIPT.parent))
    _brand(tmp_path)
    Image.new("RGBA", (300, 300), "#171717").save(tmp_path / "brand/logos/wordmark.png")
    ending = np.asarray(branding.over_last_shot(brand.load(tmp_path / "brand"), "Join the group today")).astype(int)[1060:, :, :3]
    rows = np.argwhere(np.abs(ending - ending[-1, 0]).sum(2) > 60)[:, 0] + 1060
    assert rows.max() > 1450 and rows.max() < 1520


def test_a_faint_logo_with_colours_is_not_taken_for_one_colour():
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import branding
    finally:
        sys.path.remove(str(SCRIPT.parent))
    logo = Image.new("RGBA", (200, 100), (188, 64, 67, 120))
    logo.paste((34, 85, 255, 120), (100, 0, 200, 100))
    assert not branding.one_colour(logo)


def test_the_guides_example_of_a_words_file_is_one_that_the_script_takes(tmp_path):
    guide = (SCRIPT.parents[3] / "oma/oma-campaigns/references/generated-video.md").read_text(encoding="utf-8")
    example = re.search(r"`(\[\{.+\}\])`", guide)[1]
    (tmp_path / "words.json").write_text(example, encoding="utf-8")
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import words
    finally:
        sys.path.remove(str(SCRIPT.parent))
    lines = words.read(tmp_path / "words.json", 15)
    assert [line.look for line in lines] == ["title", "tag"] and lines[0].strong == "all"
    assert all(f"`{look}`" in guide for look in words.LOOKS)


def test_a_brand_without_a_logo_file_closes_with_the_one_of_its_look(tmp_path):
    sys.path.insert(0, str(SCRIPT.parent))
    try:
        from sv import brand, branding
    finally:
        sys.path.remove(str(SCRIPT.parent))
    look = tmp_path / "look"
    look.mkdir()
    Image.new("RGBA", (300, 90), (188, 64, 67, 255)).save(look / "wordmark.png")
    cases = ((None, {"on_light": "wordmark.png"}, "wordmark.png"), (None, "wordmark.png", "wordmark.png"), ("#171717", {"on_light": "wordmark.png"}, "logos/wordmark.png"))
    for number, (logo, named, used) in enumerate(cases):
        (look / "look.json").write_text(json.dumps({"type": {"set": "editorial"}, "logo": named}), encoding="utf-8")
        work = tmp_path / str(number)
        work.mkdir()
        _brand(work, logo)
        record = brand.load(work / "brand")
        brand.wear(record, look)
        assert record.mark == (look if logo is None else work / "brand") / used and branding.logo_of(record)[1] == "wordmark.png"
