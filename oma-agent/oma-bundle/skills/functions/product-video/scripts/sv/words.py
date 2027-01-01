"""The words on a filmed picture: each line in the brand's letters, on a place that stays free while it is shown.

The cut-out model says where the subject is in the frames of a line. The line then takes the largest size and the calmest
place that keep clear of it, of the small logo, of the label and of the channels' own buttons. A line with no such place is
refused with the seconds in which it would fit: words on a face or a product are never drawn.
"""
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import brand as brands
from .photos import SIDE
from .storyboard import spoken

W, H, CELL = 1080, 1920, 8
COLS, ROWS = W // CELL, H // CELL
LEFT, RIGHT, TOP, BOTTOM = 32, 1048, 250, 1520  # a line's box stays inside: under the channels' own bar, above the caption
BUTTONS = (944, 1000)  # right of this and below it, a channel shows its buttons
SUBJECT = 15  # of 255: a bare shoulder in a close view gets little more than this, a wall 0 to 3
CLEAR = 16  # pixels between a line's box and the subject
PAD = 24  # pixels around the letters, inside the line's own box: for the plate and the soft edge
EVERY = 8  # frames between two looks at the subject
RISE, RISE_TIME, LEAVE = 20, 0.25, 0.2  # a line comes up this many pixels, in this time, and leaves in that
READABLE = 4.5  # contrast of the letters against what is behind them; under it they stand on a plate
GRID = 4  # pixels between two sizes that are tried
DOT = "·"  # between two facts in one line: "Rs. 4,000 · XS to XL"
LATE = 1.5  # seconds: a first line after this is late for people who watch without sound


@dataclass(frozen=True)
class Look:
    """How a kind of line is set: its largest and smallest letters, how heavy they are, and the height of a row."""

    most: int
    least: int
    weight: int
    lead: float
    rows: int
    title: bool = False  # in the letters of the brand's titles, else in the plain ones


LOOKS = {
    "title": Look(132, 52, 700, 1.06, 4, title=True),
    "line": Look(80, 52, 700, 1.16, 4),
    "tag": Look(64, 44, 700, 1.2, 3),
    "caption": Look(68, 52, 800, 1.16, 2),
}
PLACES = {"left": (0, 0, W // 2, H), "right": (W // 2, 0, W, H), "top": (0, 0, W, H // 2), "bottom": (0, H // 2, W, H)}


class Wrong(Exception):
    """Lines that can't be put on the film: `list` holds one plain sentence for each mistake."""

    def __init__(self, mistakes):
        super().__init__("\n".join(mistakes))
        self.list = mistakes


@dataclass
class Line:
    text: str  # as it is read, without the stars
    start: float
    end: float
    look: str = "line"
    place: str = ""
    strong: str = ""  # the word between stars
    picture: Image.Image | None = None  # drawn by somebody else, for letters that the font doesn't have
    x: int = 0  # where its box stands, in pixels
    y: int = 0
    size: int = 0
    drawn: Image.Image | None = None
    notes: list = field(default_factory=list)

    @property
    def named(self):
        return f'"{self.text}" ({self.start:g} to {self.end:g} s)'


@dataclass
class Seen:
    """One frame of the film in cells of 8 pixels."""

    subject: np.ndarray
    light: np.ndarray  # 0 to 1, as contrast is measured
    busy: np.ndarray


# ------------------------------------------------------------------------------------------------ the list of lines


def read(path, seconds):
    """The lines of a words file, in the order of their seconds. *seconds* is how long the film runs before its card."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise Wrong([f"There is no file at {path}."]) from None
    except ValueError as error:
        raise Wrong([f"{path} is not valid JSON: {error}."]) from None
    if not isinstance(data, list) or not data or not all(isinstance(item, dict) for item in data):
        raise Wrong([f'{path} must be a list of lines like {{"text": "Dry all night", "from": 1, "to": 3.5}}.'])
    lines, wrong = [], []
    for number, item in enumerate(data, 1):
        line, mistakes = one_line(item, seconds, path.parent)
        wrong += [f"line {number}: {mistake}" for mistake in mistakes]
        lines.append(line)
    if wrong:
        raise Wrong(wrong)
    return sorted(lines, key=lambda line: line.start)


def one_line(item, seconds, folder):
    wrong = [f'"{name}" is not known. Use text or picture, from, to, look, place.' for name in item if name not in {"text", "picture", "from", "to", "look", "place"}]
    text, look, place = item.get("text"), item.get("look") or "line", item.get("place") or ""
    start, end = item.get("from"), item.get("to")
    if not isinstance(text, str) or not text.strip():
        return None, [*wrong, '"text" is missing. A line with a "picture" needs it too: it says what the picture reads.']
    if not isinstance(look, str) or look not in LOOKS:
        wrong.append(f'"look" is one of {", ".join(LOOKS)}, not {look!r}.')
    if place and (not isinstance(place, str) or place not in PLACES):
        wrong.append(f'"place" is one of {", ".join(PLACES)}, not {place!r}. Leave it out and a free place is found.')
    if text.count("*") not in {0, 2} or re.search(r"\*[^*]*\s[^*]*\*|\*\*", text):
        wrong.append('only one single word may stand between stars, like "Dry *all* night".')
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (start, end)):
        return None, [*wrong, '"from" and "to" are seconds of the finished film.']
    if not 0 <= start < end <= seconds + 0.01:
        return None, [*wrong, f"{start:g} to {end:g} s is not inside the film, which runs from 0 to {seconds:.2f} s."]
    strong = re.search(r"\*(\S+)\*", text)
    line = Line(" ".join(text.replace("*", "").split()), float(start), float(end), look, place, strong[1] if strong else "")
    need = round(0.9 + 0.25 * spoken(line.text), 1)  # as long as in a storyboard: a moment to look, then four words a second
    if look != "caption" and end - start < need - 0.01:
        wrong.append(f"{end - start:.2g} seconds is too short to read {line.named}. Give it {need:g} or cut words.")
    if item.get("picture"):
        try:
            drawn = Image.open(folder / str(item["picture"])).convert("RGBA")
        except OSError:
            return line, [*wrong, f"{item['picture']} can't be read as a picture."]
        box = drawn.getchannel("A").getbbox()
        if not box or box == (0, 0, *drawn.size) and drawn.getchannel("A").getextrema()[0] == 255:
            return line, [*wrong, f"{item['picture']} has to be see-through around the words."]
        line.picture = drawn.crop(box)
    return line, wrong


def moments(lines, fps):
    """The frames in which the subject is looked for: all through each line, its first and last frame too. Those between
    are the same ones for any line, so that seconds which were named as free are found free again."""
    found = set()
    for line in lines:
        first, last = frames_of(line, fps)
        found.update((first, *range(-(-first // EVERY) * EVERY, last, EVERY), last))
    return sorted(found)


def frames_of(line, fps):
    first = round(line.start * fps)
    return first, max(first, round(line.end * fps) - 1)


# ------------------------------------------------------------------------------------------------ what is in a frame


def cells(values, how):
    """*values* of a SIDE x SIDE frame, gathered by *how* (a numpy ufunc) in the film's cells."""
    down, across = (np.arange(count) * SIDE // count for count in (ROWS, COLS))
    return how.reduceat(how.reduceat(values, down, axis=0), across, axis=1)


def seen(pixels, mask):
    """What one frame holds, from its SIDE x SIDE pixels and the model's answer (0 to 255) for them."""
    share = pixels.astype(np.float32) / 255
    plain = np.where(share <= 0.04045, share / 12.92, ((share + 0.055) / 1.055) ** 2.4) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    grey = share.mean(2)
    edges = np.zeros_like(grey)
    edges[:, 1:] += np.abs(np.diff(grey, axis=1))
    edges[1:] += np.abs(np.diff(grey, axis=0))
    each = cells(np.ones_like(grey), np.add)
    return Seen(cells(mask, np.maximum) > SUBJECT, cells(plain, np.add) / each, cells(edges, np.add) / each)


def covered(picture):
    """The cells on which a see-through picture of the film's size has something."""
    alpha = np.asarray(picture.getchannel("A"))
    return alpha.reshape(ROWS, CELL, COLS, CELL).max((1, 3)) > 8


# ------------------------------------------------------------------------------------------------ the letters


def lacks(face, text):
    """The letters of *text* that the font does not have: each is drawn as the same empty box as a code nobody uses."""
    def shape(letter):
        mask = face.getmask(letter)
        return mask.size, bytes(mask)
    lacking = shape("\U0010fffe")
    return [letter for letter in dict.fromkeys(text) if not letter.isspace() and shape(letter) == lacking]


def face_of(file, size, weight):
    """The font at this size. Without a file that opens, Pillow's own."""
    try:
        face = ImageFont.truetype(str(file), size) if file else ImageFont.load_default(size)
    except (OSError, ValueError):
        return ImageFont.load_default(size)
    try:
        axes = face.get_variation_axes()
        face.set_variation_by_axes([min(max(weight, axis["minimum"]), axis["maximum"]) if b"eight" in axis["name"] else axis["default"] for axis in axes])
    except (OSError, NotImplementedError):  # a font with one weight
        pass
    return face


def units(text):
    """The words of a line, each number with the word before it: no row ends between "Rs." and "4,000"."""
    out = []
    for word in text.split():
        if out and word[0].isdigit() and out[-1] != DOT:
            out[-1] += f" {word}"
        else:
            out.append(word)
    return out


def row(words):
    """One row of words. A dot between two facts isn't shown where the row ends or starts: the new row parts them."""
    return " ".join(words).strip(f" {DOT}")


def rows_of(words, count, face):
    """The words in *count* rows, as even as they get: the widest row is as narrow as it can be."""
    wide = {(a, b): face.getlength(row(words[a:b])) or math.inf for a in range(len(words)) for b in range(a + 1, len(words) + 1)}
    best = {(0, 0): (0.0, [])}
    for number in range(1, count + 1):
        for end in range(number, len(words) + 1):
            best[number, end] = min(((max(best[number - 1, at][0], wide[at, end]), [*best[number - 1, at][1], row(words[at:end])])
                                     for at in range(number - 1, end) if (number - 1, at) in best), key=lambda option: option[0])
    return best[count, len(words)]


def settings(line, file, least=False):
    """Every way to set the line, as (size, rows, width, height) with the room around the letters. *least*: only the smallest letters."""
    if line.picture:
        yield 0, [line.text], line.picture.width + 2 * PAD, line.picture.height + 2 * PAD
        return
    look, words = LOOKS[line.look], units(line.text)
    most = min(look.rows, sum(word != DOT for word in words))
    for size in range(look.least if least else look.most, look.least - 1, -GRID):
        face = face_of(file, size, look.weight)
        for count in range(1, most + 1):
            wide, rows = rows_of(words, count, face)
            yield size, rows, int(wide) + 2 * PAD, round(count * size * look.lead) + 2 * PAD


# ------------------------------------------------------------------------------------------------ the place


def sums(grid):
    return np.pad(np.asarray(grid, np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1)


def within(total, height, width):
    """The sum in every box of this many cells, by its top left cell."""
    return total[height:, width:] - total[:-height, width:] - total[height:, :-width] + total[:-height, :-width]


def near(frames):
    """The cells on which the subject is in any of *frames*, and those closer to it than CLEAR."""
    subject, clear = np.logical_or.reduce([frame.subject for frame in frames]), -(-CLEAR // CELL)
    return within(sums(np.pad(subject, clear)), 2 * clear + 1, 2 * clear + 1) > 0.5


def room(line):
    """The cells on which this line may stand, whatever the film shows."""
    free = np.zeros((ROWS, COLS), bool)
    left, top, right, bottom = PLACES.get(line.place, (0, 0, W, H))
    free[max(TOP, top) // CELL:min(BOTTOM, bottom) // CELL, max(LEFT, left) // CELL:min(RIGHT, right) // CELL] = True
    free[BUTTONS[1] // CELL:, BUTTONS[0] // CELL:] = False
    return free


def find(line, frames, file, taken, before):
    """(size, rows, x, y, width, height) of the best place for the line in all of *frames*, or None.

    Large letters in few rows, on calm ground, near the line *before* it: words that jump about are hard to follow."""
    shut, busy = sums(~room(line) | taken | near(frames)), sums(np.mean([frame.busy for frame in frames], axis=0))
    look, count, best = LOOKS[line.look], spoken(line.text), None
    for size, rows, width, height in settings(line, file):
        across, down = -(-width // CELL), -(-height // CELL)
        if across > COLS or down > ROWS:
            continue
        open_ = within(shut, down, across) < 0.5
        if not open_.any():
            continue
        y, x = np.mgrid[:open_.shape[0], :open_.shape[1]] * CELL
        cost = -size / look.most + 6 * within(busy, down, across) / (down * across)
        cost += 0.35 * (len(rows) - 1) / max(count - 1, 3)  # one word in a row reads slowly
        cost += 0.15 * np.abs((y + height / 2) / H - (0.74 if line.look == "caption" else 0.35))
        cost += 0.08 * np.minimum(np.abs(x + width / 2 - W / 2), np.minimum(np.abs(x - LEFT), np.abs(x + width - RIGHT))) / W  # at an edge or in the middle
        if before:
            cost += 0.5 * np.hypot(x - before.x, y - before.y) / H
        cost = np.where(open_, cost, np.inf)
        at = np.unravel_index(int(np.argmin(cost)), cost.shape)
        if best is None or cost[at] < best[0]:
            best = cost[at], (size, rows, int(x[at]), int(y[at]), across * CELL, down * CELL)
    return best and best[1]


def fits_when(line, lines, frames, file, taken, fps):
    """The stretch of the film nearest to the line's own seconds in which it would have a place and no other line is
    shown, in words."""
    need = 0.9 + 0.25 * spoken(line.text)
    numbers, found, end = sorted(frames), [], 0

    def good(first, last):
        if any(other.start < (last + 1) / fps and first / fps < other.end for other in lines if other is not line):
            return False
        return fits(line, [frames[number] for number in numbers if first <= number <= last], file, taken)

    for start, first in enumerate(numbers):  # what fits in a stretch fits in each part of it, so the end only moves on
        end = max(end, start)
        while end < len(numbers) and good(first, numbers[end]):
            end += 1
        if end > start:
            # in hundredths of a second, so that the line's first and last frames are the very ones that were looked at
            found.append((math.ceil(first / fps * 100) / 100, math.floor((numbers[end - 1] + 1) / fps * 100) / 100))
    if found := [(start, end) for start, end in found if end - start >= need]:
        start, end = min(found, key=lambda span: max(0, span[0] - line.start) + max(0, line.end - span[1]))
        return f"It fits from {start:g} to {end:g} s."
    wide, high = largest([frame for number, frame in frames.items() if line.start <= number / fps < line.end], line, taken)
    return f"Nor is there one in the rest of the film. The largest free area in these seconds is {wide} x {high} pixels: cut words, or leave it out."


def fits(line, frames, file, taken):
    """Whether the line has any place at all in *frames*, in its smallest letters."""
    shut = sums(~room(line) | taken | near(frames))
    return any((within(shut, -(-height // CELL), -(-width // CELL)) < 0.5).any() for _, _, width, height in settings(line, file, least=True)
               if height <= H and width <= W)


def largest(frames, line, taken):
    """(width, height) in pixels of the largest box that is free in all of *frames*."""
    shut = sums(~room(line) | taken | near(frames))
    best, wide = (0, 0), COLS
    for down in range(8, ROWS):  # a lower box is never narrower than a higher one
        while wide and not (within(shut, down, wide) < 0.5).any():
            wide -= 1
        if wide * down > best[0] * best[1]:
            best = wide, down
    return best[0] * CELL, best[1] * CELL


def place(lines, look_at, total, brand, fonts, marks, fps):
    """Give every line its place and draw it. *look_at* gives what is seen in the frames with these numbers, *total* is the
    number of frames in the film, *fonts* the files of the titles and of the plain letters, *marks* the see-through pictures
    that lie over the film as well."""
    frames = look_at(moments(lines, fps))
    fixed = np.logical_or.reduce([np.zeros((ROWS, COLS), bool), *(covered(mark) for mark in marks)])
    wrong, done = [], []
    for line in lines:
        file = fonts[0] if LOOKS[line.look].title else fonts[1]
        missing = [] if line.picture else lacks(face_of(file, 60, 700), line.text)
        if missing:
            wrong.append(f'{line.named}: the font has no {" ".join(missing)}. Draw this line as a see-through picture and name it in "picture".')
            continue
        first, last = frames_of(line, fps)
        looked = [(number, frames[number]) for number in sorted(frames) if first <= number <= last]
        taken = fixed.copy()
        for other in done:
            if other.start < line.end and line.start < other.end:
                taken[other.y // CELL:-(-(other.y + other.drawn.height) // CELL), other.x // CELL:-(-(other.x + other.drawn.width) // CELL)] = True
        before = done[-1] if done and line.start - done[-1].end < 1 else None
        spot = find(line, [frame for _, frame in looked], file, taken, before)
        if spot is None:
            where = f" on the {line.place}" if line.place else ""
            frames = {**frames, **look_at([number for number in range(0, total, EVERY) if number not in frames])}
            wrong.append(f"{line.named} has no free place{where}: it would stand on the subject. {fits_when(line, lines, frames, file, taken, fps)}")
            continue
        size, rows, line.x, line.y, width, height = spot
        line.size = size
        line.drawn = draw(line, rows, (width, height), [frame for _, frame in looked], brand, file)
        done.append(line)
    if wrong:
        raise Wrong(wrong)
    return done


# ------------------------------------------------------------------------------------------------ the drawing


def contrast(a, b):
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def inks(line, frames, brand, size):
    """(the letters, the word between stars, the plate or None) for what is behind the line."""
    if line.look == "tag":
        ground = brands.painted(brand, brand.accent)
        return ground["ink"], ground["ink"], ground["wall"]
    if line.look == "caption":
        return "#ffffff", "#ffffff", None
    part = np.s_[line.y // CELL:(line.y + size[1]) // CELL, line.x // CELL:(line.x + size[0]) // CELL]
    behind = np.concatenate([frame.light[part].ravel() for frame in frames])
    ends = np.percentile(behind, (4, 96))
    def worst(colour):
        return min(contrast(brands.light(colour), end) for end in ends)
    ink = max((brand.ink, brand.paper), key=worst)
    plate = None
    if worst(ink) < READABLE:
        plate = brand.paper if behind.mean() > 0.18 else brand.ink
        ink = brand.ink if plate == brand.paper else brand.paper
    strong = brands.contrast(brand.accent, plate) if plate else worst(brand.accent)
    return ink, brand.accent if strong >= 3 else ink, plate


def draw(line, rows, size, frames, brand, file):
    """The line in its box, see-through around the letters."""
    width, height = size
    ink, strong, plate = inks(line, frames, brand, size)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    if plate:
        ImageDraw.Draw(out).rounded_rectangle((0, 0, width - 1, height - 1), 20, fill=plate if line.look == "tag" else f"{plate}eb")
    if line.picture:
        out.alpha_composite(line.picture, ((width - line.picture.width) // 2, (height - line.picture.height) // 2))
        return out
    look = LOOKS[line.look]
    face = face_of(file, line.size, look.weight)
    middle = (line.x + width / 2) / W
    side = 0.5 if plate or 0.42 <= middle <= 0.58 else 0 if middle < 0.42 else 1  # from the edge of the frame it stands at
    letters = Image.new("RGBA", size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(letters)
    lead = line.size * look.lead
    up, low = face.getmetrics()
    top = (height - lead * len(rows)) / 2
    edge = {"stroke_width": round(line.size * 0.09), "stroke_fill": brand.ink} if line.look == "caption" else {}
    for number, words in enumerate(rows):
        x = PAD + (width - 2 * PAD - face.getlength(words)) * side
        base = top + lead * number + (lead + up - low) / 2
        for word in words.split():
            marked = line.strong and word.strip(".,:;!?") == line.strong.strip(".,:;!?")
            pen.text((x, base), word, font=face, fill=strong if marked else ink, anchor="ls", **edge)
            x += face.getlength(f"{word} ")
    if not plate and not edge:  # a soft edge in the other tone, for a wall that isn't even
        other = brand.paper if ink == brand.ink else brand.ink
        glow = Image.new("RGBA", size, other)
        glow.putalpha(letters.getchannel("A").filter(ImageFilter.GaussianBlur(7)).point(lambda value: min(150, value)))
        out.alpha_composite(glow)
    out.alpha_composite(letters)
    return out
