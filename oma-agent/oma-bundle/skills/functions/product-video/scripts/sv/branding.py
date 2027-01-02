"""The brand on a finished film: a small mark on a plate while it runs, and the ending with the logo and the address, over
the last shot or on a card of its own.

Everything comes from the brand record (`config.yaml`): the logo, the colours, the headline font and the address. A logo of
one tone is set in the card's own ink. A logo with colours keeps them and stands on the brand's light or dark ground.
"""
from PIL import Image, ImageColor, ImageDraw, ImageFont

from . import brand as brands

W, H = 1080, 1920
MARK_W, MARK_H = 170, 84  # the largest the mark may be
MARK_X, MARK_Y = 48, 250  # from the right and from the top: under the channels' own bar, away from their buttons
MARK_LOW = 384  # from the top, for a film with words in its upper part
MARK_PAD = 16  # the plate around the mark
MARK_PLATE = 235  # of 255: how solid the plate is
MIDDLE = "#767676"  # black and white can both be read on it: for a logo that has both
CARD_W, CARD_H = 640, 420  # the largest the logo may be on the card
COLOURED = 0.18  # a logo whose colours are richer than this keeps them
GAP = 84  # between the logo, the address and the line
BAND = 120  # the height of the band on the cards 2 and 3
VEIL = (680, 1060)  # from the top: the brand's ground starts to come up over the last shot, and is full
OVER_W, OVER_H, OVER_Y = 600, 230, 1080  # the largest the logo may be over the last shot, and where it starts: all ends above 1520


def font(brand, size, weight=600):
    """The brand's headline font at this size, or Pillow's own when the brand has none that opens."""
    try:
        face = ImageFont.truetype(str(brand.font), size)
    except (OSError, ValueError):
        return ImageFont.load_default(size)
    try:
        axes = face.get_variation_axes()
        face.set_variation_by_axes([min(max(weight, axis["minimum"]), axis["maximum"]) if b"eight" in axis["name"] else axis["default"] for axis in axes])
    except (OSError, NotImplementedError):  # a font with one weight
        pass
    return face


def fitted(text, brand, size, width):
    face = font(brand, size)
    while size > 28 and face.getlength(text) > width:
        size -= 2
        face = font(brand, size)
    return face


def lettered(brand):
    """The brand's name in its own letters, for a brand without a logo that can be opened."""
    face = fitted(brand.name, brand, 220, W * 1.6)
    left, top, right, bottom = map(round, face.getbbox(brand.name))
    out = Image.new("RGBA", (right - left + 8, bottom - top + 8), (0, 0, 0, 0))
    ImageDraw.Draw(out).text((4 - left, 4 - top), brand.name, font=face, fill=brand.ink)
    return out


def logo_of(brand):
    """(the logo without its empty border, what was used in words)."""
    if brand.mark and brand.mark.suffix.lower() != ".svg":
        try:
            pic = Image.open(brand.mark).convert("RGBA")
            return pic.crop(pic.getchannel("A").getbbox() or (0, 0, *pic.size)), brand.mark.name
        except OSError:
            pass
    return lettered(brand), "the name in letters: the record has no logo as a picture (PNG, WebP or JPG)"


def tone(pic):
    """`tile` for a logo with its own ground, `colour` for one with colours, else `one`: it may be set in any ink."""
    if pic.getchannel("A").resize((64, 64)).getextrema()[0] > 200:
        return "tile"
    seen = [p for p in pic.resize((96, 96)).getdata() if p[3] > 160]
    rich = sum((max(p[:3]) - min(p[:3])) / 255 for p in seen) / max(1, len(seen))
    spread = max((sum(p[:3]) for p in seen), default=0) - min((sum(p[:3]) for p in seen), default=0)
    return "colour" if rich > COLOURED or spread > 300 else "one"


def one_colour(pic):
    """Whether the logo is letters or a shape in a single colour, whatever that colour is: it can be shown in white."""
    seen = [p[:3] for p in pic.resize((96, 96)).getdata() if p[3] > 160]
    return bool(seen) and tone(pic) != "tile" and all(max(band) - min(band) < 48 for band in zip(*seen, strict=True))


def inked(pic, colour):
    out = Image.new("RGBA", pic.size, colour)
    out.putalpha(pic.getchannel("A"))
    return out


def within(pic, width, height):
    scale = min(width / pic.width, height / pic.height)
    return pic.resize((max(1, round(pic.width * scale)), max(1, round(pic.height * scale))), Image.Resampling.LANCZOS)


def watermark(brand, low=False):
    """A see-through picture of the film's size with the small mark in it, to be laid over every frame.

    The mark stands on a plate of its own: one film has white pages, brown walls and dark rooms, and no colour of a logo can
    be seen on all of them. A logo of one colour is white on the brand's ink. One with more keeps its colours, on the
    brand's paper or ink, whichever it is clearer on. One with its own ground needs no plate."""
    pic, _ = logo_of(brand)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    top = MARK_LOW if low else MARK_Y
    if tone(pic) == "tile":
        small = within(pic, MARK_W, MARK_H)
        out.alpha_composite(small, (W - MARK_X - small.width, top))
        return out
    plain = tone(pic) == "one" or one_colour(pic)
    small = within(inked(pic, "#ffffff") if plain else pic, MARK_W, MARK_H)
    plate = brand.ink if plain else max((brand.paper, brand.ink), key=lambda ground: clear_on(pic, ground))
    if not plain and clear_on(pic, plate) < 3:  # a part of it is lost on both
        plate = max((plate, MIDDLE), key=lambda ground: clear_on(pic, ground))
    width, height = small.width + 2 * MARK_PAD, small.height + 2 * MARK_PAD
    x = W - MARK_X - width
    ImageDraw.Draw(out).rounded_rectangle((x, top, x + width - 1, top + height - 1), 18, fill=(*ImageColor.getrgb(plate), MARK_PLATE))
    out.alpha_composite(small, (x + MARK_PAD, top + MARK_PAD))
    return out


def clear_on(pic, ground):
    """The contrast that nine in ten points of the logo have on this ground, or more."""
    seen = [p for p in pic.resize((64, 64)).getdata() if p[3] > 160]
    each = sorted(brands.contrast("#%02x%02x%02x" % p[:3], ground) for p in seen)
    return each[len(each) // 10] if each else 0


def grounded(brand, kind=1):
    """(the logo in its ink, the brand's ground it can be seen on)."""
    pic, _ = logo_of(brand)
    sort = tone(pic)
    if sort == "one":
        ground = brands.painted(brand, (brand.accent, brand.paper, brand.ink)[kind - 1])
        return inked(pic, ground["ink"]), ground
    seen = [sum(p[:3]) / 765 for p in pic.resize((64, 64)).getdata() if p[3] > 160]
    pale = sort == "colour" and sum(seen) / max(1, len(seen)) > 0.72
    return pic, brands.painted(brand, brand.ink if pale else brand.paper)


def plate(brand):
    """The logo alone on the brand's ground, as a picture that a video tool can copy."""
    pic, ground = grounded(brand)
    pic = within(pic, 880, 340)
    out = Image.new("RGB", (1080, 540), ground["wall"])
    out.paste(pic.convert("RGB"), ((1080 - pic.width) // 2, (540 - pic.height) // 2), pic.getchannel("A"))
    return out


def card(brand, line="", kind=1):
    """The last picture of the film: the logo, the address and at most one short line. The kinds 2 and 3 are for the same
    film on another account: another of the brand's grounds, where the logo can stand on it, and always a band of its colour."""
    pic, ground = grounded(brand, kind)
    wall, ink = ground["wall"], ground["ink"]
    pic = within(pic, CARD_W, CARD_H)
    out = Image.new("RGB", (W, H), wall)
    draw = ImageDraw.Draw(out)
    if kind > 1:
        top = H - BAND if kind == 2 else 0
        draw.rectangle((0, top, W, top + BAND), fill=ground["accent"])
    words = [(text, fitted(text, brand, size, W - 160)) for text, size in ((brand.url, 60), (line, 46)) if text]
    y = round((H - pic.height - GAP * len(words)) / 2) - 40
    out.paste(pic.convert("RGB"), ((W - pic.width) // 2, y), pic.getchannel("A"))
    y += pic.height + GAP
    for text, face in words:
        draw.text((W // 2, y), text, font=face, fill=ink, anchor="mm")
        y += GAP
    return out


def over_last_shot(brand, line=""):
    """The ending over the film's last picture, see-through at the top: the face or the product stays in sight, and the
    logo, the address and the line stand under it on the brand's ground, above the channels' own caption."""
    pic, ground = grounded(brand, 3)
    pic = within(pic, OVER_W, OVER_H)
    start, full = VEIL
    rise = [min(1, max(0, (y - start) / (full - start))) for y in range(H)]
    veil = Image.new("L", (1, H))
    veil.putdata([round(255 * v * v * (3 - 2 * v)) for v in rise])
    out = Image.new("RGBA", (W, H), ground["wall"])
    out.putalpha(veil.resize((W, H)))
    out.alpha_composite(pic, ((W - pic.width) // 2, OVER_Y))
    draw = ImageDraw.Draw(out)
    y = OVER_Y + pic.height + GAP
    for text, size in ((brand.url, 60), (line, 46)):
        if text:
            draw.text((W // 2, y), text, font=fitted(text, brand, size, W - 160), fill=ground["ink"], anchor="mm")
            y += GAP
    return out
