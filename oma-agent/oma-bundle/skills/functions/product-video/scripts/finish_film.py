"""Finish a film that a video tool made whole: post size, -14 LUFS, the words on screen and the brand. Its voice, music and effects stay as they are.

Usage:
  python3 -I finish_film.py OUT.mp4 PART [PART ...] --brand FOLDER [--look FOLDER] [--words WORDS.json] [--line WORDS]
                            [--card film|1|2|3|0@SECOND] [--watermark high|low|off]
                            [--over LABEL.png] [--patch SHOT.mp4[@FROM-TO]=SECOND]
                            [--track MUSIC.mp3[@SECOND] | --under MUSIC.mp3[@SECOND]] [--cover SECOND]
  python3 -I finish_film.py OUT.mp4 PART [PART ...] --end END.png@SECOND [the others]

  PART     a film, or seconds of it: film.mp4, film.mp4@3-, film.mp4@0-9.5. Several follow each other, which cuts a wrong
           shot out or puts another opening in front: opening-b.mp4@0-3 film.mp4@3-
  --brand  the brand record's folder. A small see-through logo stands at the top right after the first second, and the logo and the address close the
           film. Both are made from the record.
  --look   the campaign's look folder, with its look.json: its letters, and its logo when the record has none
  --words  the words on screen, as a list: [{"text": "Dry *all* night", "from": 1, "to": 3.5, "look": "title"}]. The seconds are those of the finished
           film. Each line gets the largest letters and the calmest place that stay clear of the person and the product in all of its seconds. A line
           without such a place is refused, and nothing is written. words-1.jpg and so on, beside OUT, show each line in full size.
             look     title (large, for the opening and names), line (the default), tag (on a plate in the brand's colour, for a price or a fact),
                      caption (spoken words: white with a dark edge)
             place    left, right, top or bottom, when the script wants one of them
             picture  a see-through picture of the line, for letters that the font doesn't have. It is placed and checked like the others
  --line   one short line under the address, such as "Join the club". Only what the plan names as the next step.
  --card   film (the default): the ending comes up over the last shot, which stays in sight above it. 1, 2 or 3: a card of its own after the film. Each
           account gets another one, so that the same film has a file of its own there. 0@SECOND: none, because the film ends on the tool's own from
           that second
  --watermark  high (the default); low, under words that stand at the top of the film; off, when the owner doesn't want it
  --end    in place of --brand: a see-through 1080 x 1920 PNG, shown over the film from that second to the end
  --over   a see-through 1080 x 1920 PNG over the whole film and its card, such as a frame of the brand's own
  --patch  the picture of a shot that was made again, laid over the film from that second. The film's sound goes on.
  --track  a licensed track in place of all the film's sound, for a film whose own voice failed. lay_voice.py comes next.
  --under  a licensed track under the film's own sound, for a film whose voice is right and whose music is thin or stops
  --test   the film is a test in a small size, never a post. Without it, a film under 720 x 1280 is refused.
  --cover  the second of the finished film that becomes cover.jpg beside OUT: give each post a folder of its own

Exit 0: done. 2: wrong usage, a missing tool or a file that doesn't fit; nothing is written.
Needs ffmpeg, ffprobe and numpy. --brand also needs Pillow and a YAML reader, which OMA's own python3 has. --look and --words also need node: the first
run installs the video tools and the cut-out model of this skill (about 500 MB). Then --words takes 1 to 3 seconds for each second with words.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lay_voice import RATE, UNDER, level, master, np, read, stop
from sv.sound import NoSound

W, H, FPS = 1080, 1920, 30
POST_W = 700  # a film from the tool that is narrower than this is a test, not a post
JOIN = 0.01  # seconds of fade on both sides of a cut, so that it doesn't click
END_FADE = 0.3  # seconds in which the logo comes in
MARK_FROM = 1.0  # the second in which the small logo comes in: the opening belongs to the story
CARD = 1.8  # seconds of the brand's card
CARD_RISE = 0.25  # seconds in which the card comes up from below
AIR, AIR_REST = 14.0, 24.0  # dB under the film: the breath of air that comes with the card, and what stays of it to the end
TRACK_OUT = 1.2  # seconds in which a licensed track goes out
FIT = f"fps={FPS},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p"


def number(text, what):
    try:
        return float(text)
    except ValueError:
        stop(f"{what}: {text!r} is not a second.")


def probe(path):
    try:
        run = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json",
                              str(path)], check=False, capture_output=True, text=True)
    except FileNotFoundError:
        stop("ffprobe is not on the PATH.")
    try:
        about = json.loads(run.stdout)
        size = about["streams"][0]
        return size["width"], size["height"], float(about["format"].get("duration") or 0)
    except (ValueError, KeyError, IndexError):
        stop(f"{path} can't be read as a film or a picture.")


def piece(text):
    """(file, first second, frames) of "film.mp4", "film.mp4@3-" or "film.mp4@0-9.5"."""
    found = re.fullmatch(r"(.+?)(?:@([\d.]+)-([\d.]*))?", text)
    file, start, end = found.groups() if found else (text, None, None)
    width, height, seconds = probe(file)
    if abs(width / height - W / H) > 0.01:
        stop(f"{file} is {width} x {height}, not 9:16: ask the tool for 9:16, never crop or stretch a finished film.")
    first = number(start, text) if start else 0.0
    last = number(end, text) if end else seconds
    if not 0 <= first < last <= seconds + 0.05:
        stop(f"{text}: {file} runs from 0 to {seconds:.2f} s.")
    return file, first, max(1, int(min(last, seconds) * FPS + 0.01) - round(first * FPS))


def overlay(path):
    if probe(path)[:2] != (W, H):
        stop(f"{path} has to be {W} x {H}, see-through where the film shows.")
    return ["-loop", "1", "-framerate", str(FPS), "-i", str(path)]


def sound_of(parts):
    """The parts' own sound, each as long as its picture, with a short fade at every cut."""
    out, fade = [], int(JOIN * RATE)
    for n, (file, first, count) in enumerate(parts):
        whole = read(file, 2, "Make the film with its sound on, or give it a --track.")
        size = count * RATE // FPS
        part = whole[round(first * RATE):][:size]
        if not len(part) or level(part) < -60:
            stop(f"{file} is silent there: make the film with its sound on, or give it a --track.")
        part = np.concatenate([part, np.zeros((size - len(part), 2))])
        ramp = np.linspace(0, 1, fade)[:, None]
        if n:
            part[:fade] *= ramp
        if n < len(parts) - 1:
            part[-fade:] *= ramp[::-1]
        out.append(part)
    return np.concatenate(out)


def track(text, seconds):
    file, _, start = text.partition("@")
    music = read(file, 2, "Take another track.")[round(number(start or "0", "--track") * RATE):][:round(seconds * RATE)]
    if len(music) < round(seconds * RATE):
        stop(f"{file} is shorter than the film from there: start it earlier or take another track.")
    size = min(int(TRACK_OUT * RATE), len(music))
    music[-size:] *= np.linspace(1, 0, size)[:, None]
    return music


def air(size, loud):
    """A soft breath of air for the card, *loud* being the film's level in dB: the film ends, but its sound doesn't break off."""
    noise = np.random.default_rng(7).standard_normal((size + 47, 2))
    total = np.cumsum(np.insert(noise, 0, 0.0, axis=0), axis=0)
    soft = total[48:] - total[:-48]  # without its hiss
    soft /= np.sqrt(np.mean(np.square(soft)))
    rise = int(CARD_RISE * RATE)
    shape = np.interp(np.arange(size), [0, rise, 3 * rise, size], [-AIR_REST, -AIR, -AIR_REST, -AIR_REST])
    return soft * 10 ** ((loud + shape) / 20)[:, None]


def which_card(text):
    """(the kind, the second from which the tool's own card shows) of "film", "2" or "0@13.2"."""
    found = re.fullmatch(r"(film)|([123])|0@(\d+(?:\.\d+)?)", text)
    if not found:
        raise argparse.ArgumentTypeError('film, 1, 2, 3, or 0@SECOND with the second from which the tool\'s own card shows, such as 0@13.2')
    return (found[1], None) if found[1] else (int(found[2]), None) if found[2] else (0, float(found[3]))


def brand_of(args, last):
    """The brand record in the letters of the campaign's look, and the lines of --words. *last* is the number of frames that
    may have words. The lines are read first: a mistake in them is named before any tool is installed."""
    needs = "--brand needs Pillow and a YAML reader ({}): run it with OMA's own python3."
    try:
        import oma_session
        oma_session.packages({"PIL": "pillow>=12,<14", "ruamel.yaml": "ruamel.yaml>=0.18,<0.20"})
        from sv import brand, film, words
    except ImportError as error:
        stop(needs.format(error))
    try:
        record = brand.load(args.brand)
        lines = words.read(args.words, last / FPS) if args.words else []
        if args.look:
            brand.wear(record, Path(args.look))
            record.font = film.font_of(film.tools(), record)
    except ImportError as error:  # the record's reader is only looked for here
        stop(needs.format(error))
    except (brand.NoBrand, film.Stop, words.Wrong) as error:
        stop(str(error))
    if not record.url:
        stop(f"{record.folder / 'config.yaml'} has no website url: the last card shows the address.")
    return record, lines


def branded(args, record, folder):
    """The mark and the card of the brand as files, and the frames the card takes."""
    from sv import branding
    mark, card = folder / "mark.png", folder / "card.png"
    if args.watermark != "off":
        branding.watermark(record, low=args.watermark == "low").save(mark)
    print(f"brand: {record.name}, {record.url}, logo: {branding.logo_of(record)[1]}")
    shown = None if args.watermark == "off" else mark
    if args.card[0] == 0:
        return shown, None, 0
    (branding.over_last_shot(record, args.line) if args.card[0] == "film" else branding.card(record, args.line, args.card[0])).save(card)
    return shown, card, round(CARD * FPS)


def worded(args, parts, total, last, record, lines, folder, mark):
    """The lines of --words, each with its place and its drawing."""
    from PIL import Image
    from sv import film, words
    from sv.photos import SIDE
    empty = []

    def look_at(numbers):
        """What is seen in these frames of the film, after the edit and before the brand."""
        if not numbers:
            return {}
        command, graph, _, shown = cut(args, parts, total)
        graph.append(f"[v{shown}]select='{'+'.join(f'eq(n,{number})' for number in numbers)}',scale={SIDE}:{SIDE}:flags=area,format=rgb24[looks]")
        raw = folder / "looks.rgb"
        command += ["-filter_complex", ";".join(graph), "-map", "[looks]", "-fps_mode", "passthrough", "-f", "rawvideo", str(raw)]
        run = subprocess.run(command, check=False, capture_output=True, text=True)
        if run.returncode or raw.stat().st_size != len(numbers) * SIDE * SIDE * 3:
            stop(f"ffmpeg could not take the frames under the words: {run.stderr[-500:]}")
        pixels = np.memmap(raw, np.uint8, "r").reshape(-1, SIDE, SIDE, 3)
        print(f"Looking for the subject in {len(numbers)} frames ...", flush=True)
        masks = film.subjects(frame.tobytes() for frame in pixels)
        found = {number: words.seen(frame, mask) for number, frame, mask in zip(numbers, pixels, masks, strict=True)}
        empty.extend(number for number, frame in found.items() if not frame.subject.any())
        return found

    try:
        lines = words.read(args.words, last / FPS)
        marks = [Image.open(file).convert("RGBA") for file in (mark, args.over) if file]
        lines = words.place(lines, look_at, last, record, film.letters_of(film.tools(), record), marks, FPS)
    except words.Wrong as error:
        stop("\n".join(error.list))
    except film.Stop as error:
        stop(str(error))
    if empty:
        print(f"WARN no subject was found at {', '.join(f'{number / FPS:.1f}' for number in empty[:6])} s: look at the words there.")
    if lines[0].start > words.LATE:
        print(f"WARN the first words come at {lines[0].start:g} s: many people watch without sound, and leave before that.")
    return lines


def cut(args, parts, total):
    """The start of an ffmpeg command and its graph: the parts at post size with the patches on them. Also the number of the
    next input, and of the last picture in the graph."""
    seconds = total / FPS
    command, graph = ["ffmpeg", "-nostdin", "-v", "error", "-y"], []
    for n, (file, first, count) in enumerate(parts):
        command += ["-i", str(file)]
        graph.append(f"[{n}:v]trim=start={first},setpts=PTS-STARTPTS,{FIT},tpad=stop=-1:stop_mode=clone,trim=end_frame={count},setpts=PTS-STARTPTS[p{n}]")
    graph.append("".join(f"[p{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v0]")
    at, shown = len(parts), 0
    for text in args.patch:
        shot, _, second = text.rpartition("=")
        file, first, count = piece(shot or stop(f"--patch {text}: say where it goes, such as shot.mp4=6"))
        begin = round(number(second, "--patch") * FPS)
        if not 0 <= begin <= total - count:
            stop(f"--patch {text}: {count / FPS:.2f} s from {begin / FPS:.2f} s don't fit in a film of {seconds:.2f} s.")
        command += ["-i", str(file)]
        graph.append(f"[{at}:v]trim=start={first},setpts=PTS-STARTPTS,{FIT},trim=end_frame={count},setpts=PTS-STARTPTS+{begin / FPS}/TB[s{at}]")
        graph.append(f"[v{shown}][s{at}]overlay=0:0:eof_action=pass:enable='between(n,{begin},{begin + count - 1})'[v{shown + 1}]")
        at, shown = at + 1, shown + 1
    return command, graph, at, shown


def picture(args, parts, total, out, mark=None, card=None, held=0, lines=()):
    """The film's picture at post size, with the patches, the words, the brand, the label and the ending on it, without sound."""
    seconds = total / FPS
    command, graph, at, shown = cut(args, parts, total)
    if held:  # before anything is laid on: words or the small logo would stay in the picture that is held
        graph.append(f"[v{shown}]tpad=stop_mode=clone:stop={held}[v{shown + 1}]")
        shown += 1
    for line in lines:
        from sv import words
        file = Path(out).with_name(f"line-{at}.png")
        line.drawn.save(file)
        command += ["-loop", "1", "-framerate", str(FPS), "-i", str(file)]
        first, last = words.frames_of(line, FPS)
        moves = line.look != "caption"  # spoken words are there at once
        fades = f",fade=in:st={first / FPS}:d={words.RISE_TIME}:alpha=1,fade=out:st={(last + 1) / FPS - words.LEAVE}:d={words.LEAVE}:alpha=1" if moves else ""
        y = f"'{line.y}+{words.RISE}*pow(max(0,1-(t-{first / FPS})/{words.RISE_TIME}),3)'" if moves else line.y
        graph.append(f"[{at}:v]format=rgba{fades}[w{at}]")
        graph.append(f"[v{shown}][w{at}]overlay=x={line.x}:y={y}:enable='between(n,{first},{last})'[v{shown + 1}]")
        at, shown = at + 1, shown + 1
    if mark:
        until = total if args.card[1] is None else round(args.card[1] * FPS)  # the tool's own card has the logo already
        command += overlay(mark)
        graph.append(f"[{at}:v]format=rgba,fade=in:st={MARK_FROM}:d={END_FADE}:alpha=1[mark]")
        graph.append(f"[v{shown}][mark]overlay=0:0:enable='gte(t,{MARK_FROM})*lt(n,{until})'[v{shown + 1}]")
        at, shown = at + 1, shown + 1
    if card:
        command += overlay(card)
        if args.card[0] == "film":
            graph.append(f"[{at}:v]format=rgba,fade=in:st={seconds}:d={END_FADE}:alpha=1[card]")
            graph.append(f"[v{shown}][card]overlay=0:0:enable='gte(n,{total})'[v{shown + 1}]")
        else:
            graph.append(f"[v{shown}][{at}:v]overlay=x=0:y='H*pow(max(0,1-(t-{seconds})/{CARD_RISE}),3)':enable='gte(n,{total})'[v{shown + 1}]")
        at, shown = at + 1, shown + 1
    if args.over:
        command += overlay(args.over)
        graph.append(f"[v{shown}][{at}:v]overlay=0:0[v{shown + 1}]")
        at, shown = at + 1, shown + 1
    if args.end:
        file, _, second = args.end.rpartition("@")
        begin = number(second, "--end") if file else stop(f"--end {args.end}: say from which second, such as end.png@13")
        if not 0 <= begin < seconds - 1:
            stop(f"--end {args.end}: people need at least a second to read it, and the film runs {seconds:.2f} s.")
        command += overlay(file)
        graph.append(f"[{at}:v]format=rgba,fade=in:st={begin}:d={END_FADE}:alpha=1[end]")
        graph.append(f"[v{shown}][end]overlay=0:0:enable='gte(t,{begin})'[v{shown + 1}]")
        shown += 1
    command += ["-filter_complex", ";".join(graph), "-map", f"[v{shown}]", "-frames:v", str(total + held), "-r", str(FPS), "-c:v", "libx264", "-crf", "17",
                "-preset", "medium", "-pix_fmt", "yuv420p", str(out)]
    run = subprocess.run(command, check=False, capture_output=True, text=True)
    if run.returncode:
        stop(f"ffmpeg could not make the picture: {run.stderr[-500:]}")


def frame_at(film, second, out, what):
    run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(second), "-i", str(film), "-frames:v", "1", "-q:v", "2", str(out)],
                         check=False, capture_output=True, text=True)
    if run.returncode or not out.is_file():
        stop(f"{what}: ffmpeg could not take that frame. {run.stderr[-300:]}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Finish a film that a video tool made whole.")
    parser.add_argument("out")
    parser.add_argument("parts", nargs="+", metavar="PART")
    parser.add_argument("--brand")
    parser.add_argument("--look")
    parser.add_argument("--words")
    parser.add_argument("--line", default="")
    parser.add_argument("--card", type=which_card)
    parser.add_argument("--watermark", choices=("high", "low", "off"))
    parser.add_argument("--end")
    parser.add_argument("--over")
    parser.add_argument("--patch", action="append", default=[])
    parser.add_argument("--track")
    parser.add_argument("--under")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--cover", type=float)
    args = parser.parse_args(argv)
    if args.track and args.under:
        stop("--track takes the place of the film's sound and --under keeps it: give one of them.")
    if args.brand and args.end:
        stop("--brand makes the ending from the brand record and --end is one you made: give one of them.")
    if args.card and args.card[0] == 0 and (args.line or args.watermark == "off"):
        stop("--card 0@SECOND adds only the small logo: --line and --watermark off have nothing to do there.")
    if not args.brand and (args.line or args.look or args.words or args.card is not None or args.watermark):
        stop("--look, --words, --line, --card and --watermark belong to --brand.")
    args.card = args.card or ("film", None)
    parts = [piece(text) for text in args.parts]
    if Path(args.out).resolve() in {Path(file).resolve() for file, *_ in parts}:
        stop("OUT has to be another file than the tool's film: keep the film as it came.")
    for file in dict.fromkeys(file for file, *_ in parts):
        width, height, _ = probe(file)
        if width < POST_W:
            says = f"{file} is {width} x {height}: only for a test, never for a post. Making it larger doesn't make it sharp: a post needs 1080p."
            if not args.test:
                stop(f"{says} For a test the owner asked for, add --test.")
            print(f"TEST {says}")
    total = sum(count for *_, count in parts)
    seconds = total / FPS
    if args.card[1] is not None and not MARK_FROM < args.card[1] < seconds:
        stop(f"--card 0@{args.card[1]}: the film runs {seconds:.2f} s, and the small logo comes in after {MARK_FROM:.0f} s.")
    if args.cover is not None and not 0 <= args.cover < seconds:
        stop(f"--cover {args.cover}: the film runs {seconds:.2f} s.")
    if args.over:
        overlay(args.over)  # its size is checked before --words reads it
    with tempfile.TemporaryDirectory() as folder:
        mark, card, held, lines = None, None, 0, []
        if args.brand:
            last = total if args.card[1] is None else round(args.card[1] * FPS)  # the tool's own card has no room for words
            record, lines = brand_of(args, last)
            mark, card, held = branded(args, record, Path(folder))
            if lines:
                lines = worded(args, parts, total, last, record, lines, Path(folder), mark)
        whole = seconds + held / FPS
        sound = track(args.track, whole) if args.track else sound_of(parts)
        if held and not args.track:
            size = int(JOIN * RATE)
            sound[-size:] *= np.linspace(1, 0, size)[:, None]
            sound = np.concatenate([sound, air(held * RATE // FPS, level(sound))])
        if args.under:
            music = track(args.under, whole)
            sound = sound + music * 10 ** ((level(sound) - UNDER - level(music)) / 20)
        silent, still = Path(folder) / "picture.mp4", Path(folder) / "cover.jpg"
        picture(args, parts, total, silent, mark, card, held, lines)
        if args.cover is not None:
            frame_at(silent, args.cover, still, f"--cover {args.cover}")
        for number, line in enumerate(lines, 1):
            frame_at(silent, (line.start + line.end) / 2, Path(folder) / f"words-{number}.jpg", line.named)
        loud, peak = master(silent, sound, args.out)
        print(f"wrote {args.out}: {W}x{H}, {whole:.2f} s, {loud:.1f} LUFS, peak {peak:.1f} dB")
        if args.cover is not None:
            cover = Path(args.out).with_name("cover.jpg")
            shutil.move(still, cover)
            print(f"wrote {cover}")
        # an earlier run can have left more of them: they show words that this film doesn't have
        for old in Path(args.out).parent.glob("words-*.jpg"):
            if re.fullmatch(r"words-\d+\.jpg", old.name):
                old.unlink()
        for number, line in enumerate(lines, 1):
            shutil.move(Path(folder) / f"words-{number}.jpg", Path(args.out).with_name(f"words-{number}.jpg"))
            print(f"words-{number}.jpg: {line.named}, {line.look}, {f'{line.size} px' if line.size else 'your picture'}, from {line.x}, {line.y}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoSound as error:
        stop(str(error))
