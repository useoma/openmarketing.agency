"""Lay a spoken voice over a finished film: each line on its second, the music lower while somebody speaks, -14 LUFS.

Usage:
  python3 -I lay_voice.py FILM.mp4 SCRIPT.json VOICE OUT.mp4 [--no-music]

  FILM    the finished film with its music, from any tool: the scenes, Cinetic, or a video tool's film after the edit.
          Its picture is copied, not made again.
  SCRIPT  the file that screen-tutorial's voice.mjs read: {"lines": [{"id", "text", "at"}]}. "at" is the second of the
          film where the line starts.
  VOICE   the folder voice.mjs wrote. It has lines/<id>.wav (an .mp3 from a voice service works too).

Prints where each line starts and ends, and how far it is above the music.
Exit 0: done. 2: a line doesn't fit, wrong usage, a missing tool or an unreadable file; nothing is written.
Needs ffmpeg and numpy.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import numpy as np
except ImportError:  # one of OMA's session containers has a bare Python: the video check's helper installs numpy once
    try:
        import oma_session
        oma_session.packages({"numpy": "numpy>=1.26,<3"})
        import numpy as np
    except ImportError:
        print("lay_voice.py needs numpy: run it with OMA's own python3.", file=sys.stderr)
        sys.exit(2)
from sv.sound import LOUD, TRUE_PEAK, NoSound, loudness

RATE = 48000
SPEECH = -20.0  # dB: the level of every line while somebody talks
UNDER = 12.0  # dB: how far the music is under a line
REST = 5.0  # dB: how much louder the music is where nobody talks
EFFECTS_UNDER = 3.0  # dB: how far the loudest effect of a film without music peaks under the voice's own level
BREATH = 0.7  # seconds: in a shorter pause the music stays low
FADE = 0.2  # seconds the music takes to go down or up


def stop(message) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(2)


def read(path, channels, advice):
    try:
        run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", str(channels), "-ar", str(RATE), "-f", "f32le", "-"],
                             check=False, capture_output=True)
    except FileNotFoundError:
        stop("ffmpeg is not on the PATH.")
    if run.returncode or not run.stdout:
        stop(f"{path} has no sound that can be read. {advice} {run.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(run.stdout, np.float32).astype(np.float64).reshape(-1, channels)


def without_music(film):
    """The sound of a film made without music: its effects, or silence when it has no sound at all."""
    run = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "default=nw=1", str(film)],
                         check=False, capture_output=True, text=True)
    seconds = re.search(r"^duration=([\d.]+)", run.stdout, re.M)
    if run.returncode or not seconds:
        stop(f"{film} can't be read. {run.stderr[-300:]}")
    if "codec_type=audio" in run.stdout:
        return read(film, 2, "Make the film again.")
    return np.zeros((round(float(seconds[1]) * RATE), 2))


def level(sound):
    """dB while something sounds: the loud tenths of a second only, so a pause doesn't make it quieter."""
    size = RATE // 10
    parts = np.array([np.mean(np.square(sound[a:a + size])) for a in range(0, max(1, len(sound) - size + 1), size)]) + 1e-12
    return float(10 * np.log10(np.mean(parts[parts > parts.max() / 100])))


def trimmed(sound, file):
    """The line without the silence around it, so that it starts on the second it is given."""
    size = RATE // 100
    parts = np.array([np.abs(sound[a:a + size]).max() for a in range(0, len(sound), size)])
    if parts.max() < 0.001:  # -60 dB
        stop(f"{file} is silent: make that line again.")
    heard = np.flatnonzero(parts > parts.max() / 100)
    return sound[max(0, heard[0] - 3) * size:(heard[-1] + 6) * size]


def placed(script):
    """The lines of the script in the order of the film, each with a name and a second."""
    try:
        lines = json.loads(Path(script).read_text(encoding="utf-8"))["lines"]
        for line in lines:
            if not isinstance(line["id"], str) or isinstance(line["at"], bool) or not isinstance(line["at"], (int, float)) or not line["at"] >= 0:
                raise ValueError(f"id {line['id']!r}, at {line['at']!r}")
        return sorted(lines, key=lambda line: line["at"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        stop(f'{script} can\'t be read as a script whose lines all have an "id" and an "at" of 0 or more seconds: {error!r}')


def spoken(script, voice, seconds):
    """[(id, first sample, sound)] in the order of the film. Stops when a line has no place."""
    out = []
    for line in placed(script):
        files = [f for f in (Path(voice) / "lines" / f"{line['id']}{kind}" for kind in (".wav", ".mp3")) if f.is_file()]
        if not files:
            stop(f"{voice}/lines has no {line['id']}.wav: make the voice first.")
        if len(files) > 1:
            stop(f"{voice}/lines has {files[0].name} and {files[1].name}: delete the one that is not this film's voice.")
        sound = trimmed(read(files[0], 1, "Make that line again.")[:, 0], files[0])
        out.append((line["id"], round(line["at"] * RATE), sound * 10 ** ((SPEECH - level(sound)) / 20)))
    ends = [(start + len(sound)) / RATE for _, start, sound in out]
    for (name, *_), end, (after, start, _) in zip(out, ends, out[1:]):
        if end > start / RATE:
            stop(f"{name} ends at {end:.2f} s and {after} starts at {start / RATE:.2f} s: move it, speed it up a little or shorten the words.")
    if out and ends[-1] > seconds:
        stop(f"{out[-1][0]} ends at {ends[-1]:.2f} s and the film at {seconds:.2f} s: start it earlier or shorten the words.")
    return out


def lowered(music, lines):
    """The music, under each line by the same distance, and a little louder where nobody talks."""
    quiet = SPEECH - UNDER
    gain = np.full(len(music), quiet + REST - level(music))
    for _, start, sound in lines:
        end = start + len(sound)
        gain[start:end] = min(quiet - level(music[start:end]), quiet + REST - level(music))
    for (_, start, sound), (_, after, _) in zip(lines, lines[1:]):
        end = start + len(sound)
        if after - end < BREATH * RATE:
            gain[end:after] = max(gain[end - 1], gain[after])
    size = int(FADE * RATE)
    # the fade is over when the line starts, so it is taken from the lowest gain nearby
    step = size // 20
    coarse = np.array([gain[max(0, a - size):a + size + step].min() for a in range(0, len(gain), step)])
    smooth = np.interp(np.arange(len(gain)), np.arange(len(coarse)) * step, coarse)
    padded = np.pad(smooth, (size // 2, size - size // 2 - 1), mode="edge")
    total = np.cumsum(np.insert(padded, 0, 0.0))  # a moving average: a convolution takes minutes on a long film
    return music * (10 ** ((total[size:] - total[:-size]) / size / 20))[:, None]


def master(film, sound, out):
    """Write the film with this sound at -14 LUFS. Returns (LUFS, dBTP) of the file. OUT appears only when it is right."""
    with tempfile.TemporaryDirectory() as folder:
        wav, made = Path(folder) / "mix.wav", Path(folder) / "film.mp4"
        room = 0.9 / max(0.9, np.abs(sound).max())
        with wave.open(str(wav), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes((sound * room * 32767).astype("<i2").tobytes())
        gain, ceiling, loud, peak = LOUD - loudness(["-i", str(wav)])[0], 0.75, 0.0, 0.0
        for _ in range(8):
            run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(film), "-i", str(wav), "-filter_complex",
                                  f"[1:a]volume={gain:.2f}dB,aresample=192000,alimiter=limit={ceiling:.3f}:attack=2:release=80:level=false,aresample=48000[mix]",
                                  "-map", "0:v:0", "-map", "[mix]", "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "copy", "-c:a", "aac",
                                  "-b:a", "192k", "-ac", "2", "-movflags", "+faststart", str(made)], check=False, capture_output=True, text=True)
            if run.returncode:
                stop(f"ffmpeg could not write the film: {run.stderr[-400:]}")
            loud, peak = loudness(["-i", str(made)])
            if abs(loud - LOUD) <= 0.8 and peak <= TRUE_PEAK:
                shutil.move(made, out)
                return loud, peak
            if peak > TRUE_PEAK:
                ceiling *= 10 ** ((TRUE_PEAK - 0.4 - peak) / 20)
            else:
                gain += LOUD - loud
    stop(f"The film stays at {loud:.1f} LUFS with a peak of {peak:.1f} dB, not {LOUD:.0f} and {TRUE_PEAK}: take another track or make the lines again.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lay a spoken voice over a finished film.")
    for name in ("film", "script", "voice", "out"):
        parser.add_argument(name)
    parser.add_argument("--no-music", action="store_true", help="the film was made without music: only the voice, with its effects well under it")
    args = parser.parse_args(argv)
    if Path(args.film).resolve() == Path(args.out).resolve():
        stop("OUT has to be another file than FILM: keep the film without the voice.")
    music = without_music(args.film) if args.no_music else read(args.film, 2, "A film gets its music first, or --no-music when it needs none.")
    lines = spoken(args.script, args.voice, len(music) / RATE)
    if not lines:
        stop(f"{args.script} has no lines.")
    if args.no_music:
        bed = music * min(1.0, 10 ** ((SPEECH - EFFECTS_UNDER) / 20) / max(1e-9, float(np.abs(music).max())))
    elif level(music) < -80:
        stop(f"{args.film} is silent: give it its music first, or say --no-music when it needs none.")
    else:
        bed = lowered(music, lines)
    mix = bed.copy()
    for name, start, sound in lines:
        end = start + len(sound)
        mix[start:end] += sound[:, None]
        print(f"{name}: {start / RATE:.2f} to {end / RATE:.2f} s" + ("" if args.no_music else f", {level(sound) - level(bed[start:end]):.0f} dB above the music"))
    loud, peak = master(args.film, mix, args.out)
    print(f"wrote {args.out}: {loud:.1f} LUFS, peak {peak:.1f} dB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoSound as error:
        stop(str(error))
