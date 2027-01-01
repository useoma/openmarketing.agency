"""The voice of a story film: put each line on its second, make its mouth shapes, and check that people can hear it.

Usage:
  python3 -I voice.py lay SCRIPT.json VOICE FILM [--fps 30]
  python3 -I voice.py check VIDEO.mp4 FILM

  lay    SCRIPT.json is the file that screen-tutorial's voice.mjs read, with "at" (seconds in the film) and, for a line that
         a character says, "who" added to its lines. VOICE is the folder voice.mjs wrote (it has lines/<id>.wav). FILM is the
         Cinetic project. Cuts the silence around each line, brings all lines to one loudness and writes
         FILM/public/voice/<id>.wav and FILM/src/films/main/voice.json: file, first frame, length and one mouth shape a
         frame (0 closed, 1 open, 2 wide).
  check  finds each line in the finished film and measures it against everything else that sounds with it.

Exit 0: done, or every line passes. 1: a line fails. 2: wrong usage, a missing tool or an unreadable file.
Needs ffmpeg and numpy.

The loudness of a line, the mouth's smoothing and the limits of the check are adapted from lubomier/explainer-video-skill
(MIT, see LICENSE.txt).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import NoReturn

try:
    import numpy as np
except ImportError:  # one of OMA's session containers has a bare Python: the video check's helper installs numpy once
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "product-video/scripts"))
    try:
        import oma_session
        oma_session.packages({"numpy": "numpy>=1.26,<3"})
        import numpy as np
    except ImportError:
        print("voice.py needs numpy: run it with OMA's own python3.", file=sys.stderr)
        sys.exit(2)

RATE = 48000
SPEECH = -23.0  # dB: the level of every line while somebody talks
PEAK = -2.0
OPEN, WIDE = 0.25, 0.65  # share of the line's loud parts; tuned on the local voice, so that the mouth shuts between words
HOLD = 3  # frames a mouth keeps its shape at least: faster flickers
OVER = 8.0  # dB: how far a line has to be above the music and the effects
DROWNED = 3.0  # and never less than this for 0.4 s
UNHEARD = -6.0  # under this it is not the line that was measured: it isn't there
JUMP = 3.0  # dB between a line and the middle one


def stop(message) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(2)


def read(path):
    ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or stop("ffmpeg is not on the PATH (or in FFMPEG).")
    run = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                         check=False, capture_output=True)
    if run.returncode or not run.stdout:
        stop(f"{path} has no sound that can be read. {run.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(run.stdout, np.float32).astype(np.float64)


def write(path, sound):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


def db(sound):
    return 10 * np.log10(np.mean(np.square(sound)) + 1e-12) if len(sound) else -120.0


def windows(length, seconds=0.4, hop=0.1):
    size, step = int(seconds * RATE), int(hop * RATE)
    return [(a, a + size) for a in range(0, max(1, length - size + 1), step)]


def speech(sound):
    """The level while somebody talks: the loud windows only, so a pause does not make a line quieter."""
    levels = np.array([db(sound[a:b]) for a, b in windows(len(sound))])
    loud = levels[levels > levels.max() - 20]
    return float(10 * np.log10(np.mean(10 ** (loud / 10))))


def trimmed(sound):
    """The line without the silence around it, so that it starts on the second it is given."""
    size = RATE // 100
    levels = np.array([db(sound[a:a + size]) for a in range(0, len(sound), size)])
    heard = np.flatnonzero(levels > levels.max() - 40)
    return sound[max(0, heard[0] - 3) * size:(heard[-1] + 6) * size]


def mouths(sound, fps):
    """One shape a frame from the loudness: opens fast, closes slower, keeps each shape for a moment, ends closed."""
    size = RATE / fps
    count = int(np.ceil(len(sound) / size))
    loud = np.array([np.sqrt(np.mean(np.square(sound[int(n * size):int((n + 1) * size) + 1]))) for n in range(count)])
    loud = loud / max(1e-9, np.percentile(loud, 95))
    shapes, level, shape, kept = [], 0.0, 0, HOLD
    for value in loud:
        level += (value - level) * (0.8 if value > level else 0.6)
        wanted = 0 if level < OPEN else 1 if level < WIDE else 2
        if wanted != shape and kept >= HOLD:
            shape, kept = wanted, 0
        kept += 1
        shapes.append(shape)
    return shapes[:-2] + [0, 0] if count > 2 else [0] * count


def lay(script, voice, film, fps):
    try:
        lines = json.loads(Path(script).read_text(encoding="utf-8"))["lines"]
    except (OSError, ValueError, KeyError) as error:
        stop(f"{script} can't be read as a script with lines: {error}")
    missing = [line["id"] for line in lines if not isinstance(line.get("at"), (int, float))]
    if missing:
        stop(f'no "at" (the second it starts in the film) for: {", ".join(missing)}')
    lines = sorted(lines, key=lambda line: line["at"])
    sounds = [trimmed(read(Path(voice) / "lines" / f"{line['id']}.wav")) for line in lines]
    for line, sound, following in zip(lines, sounds, lines[1:]):
        end = line["at"] + len(sound) / RATE
        if end > following["at"]:
            stop(f"{line['id']} ends at {end:.2f} s and {following['id']} starts at {following['at']:.2f} s: move it or shorten the words")
    level = min([SPEECH] + [PEAK - 20 * np.log10(np.abs(sound).max()) + speech(sound) for sound in sounds])
    out, found = Path(film) / "public/voice", {}
    out.mkdir(parents=True, exist_ok=True)
    for line, sound in zip(lines, sounds):
        write(out / f"{line['id']}.wav", sound * 10 ** ((level - speech(sound)) / 20))
        shapes = mouths(sound, fps)
        found[line["id"]] = {**({"who": line["who"]} if line.get("who") else {}), "src": f"voice/{line['id']}.wav",
                             "at": round(line["at"] * fps), "frames": len(shapes), "mouth": shapes}
        print(f"{line['id']}: {line['at']:.2f} to {line['at'] + len(sound) / RATE:.2f} s, says {line.get('who') or 'the narrator'}")
    target = Path(film) / "src/films/main/voice.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"fps": fps, "lines": found}) + "\n", encoding="utf-8")
    print(f"wrote {target}")
    return 0


def place(mix, line, start):
    """Where the line really starts: encoders move the sound by a few milliseconds."""
    slack = RATE // 20
    a = max(0, start - slack)
    part = mix[a:start + len(line) + slack]
    if len(part) < len(line):
        return None
    size = len(part) + len(line)
    match = np.fft.irfft(np.fft.rfft(part, size) * np.conj(np.fft.rfft(line, size)), size)
    return a + int(np.argmax(match[:len(part) - len(line) + 1]))


def check(video, film):
    try:
        voice = json.loads((Path(film) / "src/films/main/voice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        stop(f"{film} has no voice.json that can be read, run lay first: {error}")
    mix, measured, failed = read(video), {}, False
    for name, line in voice["lines"].items():
        said = read(Path(film) / "public" / line["src"])
        start = place(mix, said, round(line["at"] / voice["fps"] * RATE))
        over, level = [], []
        for a, b in windows(len(said)) if start is not None else []:
            own, all_of_it = said[a:b], mix[start + a:start + b]
            if db(own) < speech(said) - 10:
                continue
            heard = own * (np.dot(own, all_of_it) / np.dot(own, own))  # the line as loud as it is in the film
            over.append(db(heard) - db(all_of_it - heard))
            level.append(db(heard) - db(own))
        measured[name] = (line["at"] / voice["fps"], over, float(np.median(level)) if level else -120.0)
    heard_levels = [level for _, over, level in measured.values() if over and np.median(over) >= UNHEARD]
    middle = float(np.median(heard_levels)) if heard_levels else 0.0
    for name, (at, over, level) in measured.items():
        usual, worst = (float(np.median(over)), min(over)) if over else (-120.0, -120.0)
        why = []
        if usual < UNHEARD:
            why.append("the line is not heard: is <Voice> in the film, and did the film change after lay?")
        elif usual < OVER:
            why.append(f"lower the music under the voice; at least {OVER:.0f} dB")
        elif worst < DROWNED:
            why.append("an effect or a loud beat covers a word: move it or make it quieter")
        if usual >= UNHEARD and abs(level - middle) > JUMP:
            why.append(f"it is {level - middle:+.1f} dB from the other lines; at most {JUMP:.0f}")
        failed = failed or bool(why)
        print(f"{'FAIL' if why else 'PASS'} {name} at {at:.1f} s: {usual:.1f} dB over music and effects, {worst:.1f} at its worst"
              + (f". {'. '.join(why)}" if why else ""))
    print("FAIL" if failed or not measured else "PASS")
    return 1 if failed or not measured else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    jobs = parser.add_subparsers(dest="job", required=True)
    one = jobs.add_parser("lay")
    one.add_argument("script")
    one.add_argument("voice")
    one.add_argument("film")
    one.add_argument("--fps", type=int, default=30)
    two = jobs.add_parser("check")
    two.add_argument("video")
    two.add_argument("film")
    args = parser.parse_args(argv)
    return lay(args.script, args.voice, args.film, args.fps) if args.job == "lay" else check(args.video, args.film)


if __name__ == "__main__":
    sys.exit(main())
