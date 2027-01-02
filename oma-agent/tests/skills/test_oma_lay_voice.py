"""Behaviour contracts of ``lay_voice.py``: a voice over any finished film, each line on its second and above the music."""

import importlib.util
import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

SKILLS = Path(__file__).resolve().parents[2] / "oma-bundle/skills"
SCRIPT = SKILLS / "functions/product-video/scripts/lay_voice.py"
RATE = 48000
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def _line(path, seconds, pitch):
    """A line as the voice engine leaves it: syllables, with silence before and after."""
    t = np.arange(int(seconds * RATE)) / RATE
    tone = 0.4 * np.sin(2 * math.pi * pitch * t) * np.sin(math.pi * 4 * t) ** 2
    quiet = np.zeros(int(0.4 * RATE))
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.concatenate([quiet, tone, quiet]) * 32767).astype("<i2").tobytes())


@pytest.fixture
def work(tmp_path):
    """An 8 second film with a steady 330 Hz bed, and two lines at 700 and 900 Hz."""
    lines = tmp_path / "voice/lines"
    lines.mkdir(parents=True)
    _line(lines / "one.wav", 1.5, 700)
    _line(lines / "two.wav", 1.5, 900)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=108x192:r=30:d=8", "-f", "lavfi", "-i",
                    "sine=frequency=330:sample_rate=48000:duration=8,volume=6dB", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(tmp_path / "film.mp4")], check=True, timeout=60)
    return tmp_path


def _lay(work, one=1.0, two=5.0, film="film.mp4", *more):
    (work / "script.json").write_text(json.dumps({"lines": [{"id": "one", "text": "One.", "at": one}, {"id": "two", "text": "Two.", "at": two}]}),
                                      encoding="utf-8")
    return subprocess.run([sys.executable, "-I", str(SCRIPT), str(work / film), str(work / "script.json"), str(work / "voice"), str(work / "out.mp4"), *more],
                          check=False, capture_output=True, text=True, timeout=120)


def _band(sound, start, end, pitch):
    """How loud one tone is between two seconds."""
    part = sound[int(start * RATE):int(end * RATE)]
    found = np.abs(np.fft.rfft(part * np.hanning(len(part))))
    at = round(pitch * len(part) / RATE)
    return 20 * math.log10(found[at - 12:at + 13].max() + 1e-9)


def test_each_line_is_on_its_second_and_above_the_music_and_the_film_has_the_right_loudness(work):
    run = _lay(work)
    assert run.returncode == 0, run.stderr
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(work / "out.mp4"), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], check=True,
                         capture_output=True).stdout
    sound = np.frombuffer(raw, np.float32).astype(float)
    for pitch, start in ((700, 1.0), (900, 5.0)):
        assert _band(sound, start, start + 1.5, pitch) > _band(sound, start, start + 1.5, 330) + 3
        assert _band(sound, start, start + 1.5, pitch) > _band(sound, start - 0.9, start - 0.1, pitch) + 25
    assert _band(sound, 3.2, 4.2, 330) > _band(sound, 1.2, 2.2, 330) + 3  # the music comes back where nobody talks
    level = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(work / "out.mp4"), "-af", "ebur128", "-f", "null", "-"], check=True,
                           capture_output=True, text=True).stderr
    assert abs(float(level.rsplit("I:", 1)[1].split("LUFS")[0]) + 14) <= 1


@pytest.mark.parametrize(("one", "two", "says"), [(1.0, 2.0, "one ends at"), (1.0, 7.5, "two ends at"), (-0.5, 5.0, "0 or more seconds"),
                                                  ("1.5", 5.0, "0 or more seconds")])
def test_a_line_without_room_or_a_real_second_is_refused_and_nothing_is_written(work, one, two, says):
    run = _lay(work, one, two)
    assert run.returncode == 2 and says in run.stderr and not (work / "out.mp4").exists()


def test_a_silent_line_and_two_files_for_one_line_are_named(work):
    _line(work / "voice/lines/two.wav", 0, 900)
    run = _lay(work)
    assert run.returncode == 2 and "two.wav is silent" in run.stderr
    shutil.copy(work / "voice/lines/one.wav", work / "voice/lines/one.mp3")
    run = _lay(work)
    assert run.returncode == 2 and "one.wav and one.mp3" in run.stderr


def test_a_film_that_misses_its_loudness_is_not_handed_over(work, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("lay_voice", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "loudness", lambda args: (-17.0, -3.0))
    with pytest.raises(SystemExit) as stopped:
        module.master(work / "film.mp4", np.zeros((8 * RATE, 2)), work / "out.mp4")
    assert stopped.value.code == 2 and "-17.0 LUFS" in capsys.readouterr().err and not (work / "out.mp4").exists()


def test_a_film_without_music_is_sent_back(work):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(work / "film.mp4"), "-an", "-c:v", "copy", str(work / "mute.mp4")], check=True)
    run = _lay(work, film="mute.mp4")
    assert run.returncode == 2 and "music first" in run.stderr


@pytest.mark.parametrize("effects", [False, True])
def test_a_film_that_needs_no_music_gets_only_its_voice_over_quiet_effects(work, effects):
    """The owner's rule: music only when a film needs it. Such a film has a few effects, or no sound at all."""
    sound = ["-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=8,volume='if(between(t,3.5,3.7),8,0)':eval=frame", "-map", "0:v", "-map", "1:a",
             "-c:a", "aac"] if effects else ["-an"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(work / "film.mp4"), *sound, "-c:v", "copy", str(work / "plain.mp4")], check=True, timeout=60)
    run = _lay(work, 1.0, 5.0, "plain.mp4", "--no-music")
    assert run.returncode == 0, run.stderr
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(work / "out.mp4"), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], check=True,
                         capture_output=True).stdout
    made = np.frombuffer(raw, np.float32).astype(float)
    voice = _band(made, 1.0, 2.5, 700)
    assert voice > _band(made, 1.0, 2.5, 330) + 25  # nothing plays under the voice
    heard = _band(made, 3.4, 3.8, 330)
    assert voice - 30 < heard < voice if effects else heard < voice - 40


def test_every_way_to_make_a_film_leads_to_this_command():
    """Scenes, Cinetic and a video tool's film all get their voice the same way, from one kit in one place."""
    guide = (SKILLS / "oma/oma-campaigns/references/video-types.md").read_text(encoding="utf-8")
    making = guide.split("### Making the voice\n")[1].split("\n## ")[0]
    assert SCRIPT.name in making and "`at`" in making
    pages = [SKILLS / "functions" / page for page in
             ("product-video/SKILL.md", "product-video/references/sound.md", "story-video/SKILL.md", "ugc-video/SKILL.md")]
    assert all(SCRIPT.name in page.read_text(encoding="utf-8") for page in pages)
    assert "setup.sh saves/tutorial-kit" in making and "setup.sh saves/tutorial-kit" in pages[2].read_text(encoding="utf-8")
