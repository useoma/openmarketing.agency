"""The brand as pictures that a video tool can copy: its logo, the last card, and one sheet with the product's photos.

Usage:
  python3 -I brand_refs.py FOLDER --brand BRAND [--line WORDS] [--card 1|2|3] [--photo PHOTO ...]

  FOLDER   where the pictures go. It is made when it isn't there.
  --brand  the brand record's folder, with its config.yaml: logo, colours, headline font and address come from there
  --line   one short line under the address, such as "Join the club". Only what the plan names as the next step.
  --card   1 (the default), 2 or 3: the look of the card
  --photo  the product's photos, 1 to 8, the most important one first

Writes card.png (1080 x 1920, the film's last picture) and logo.png (the logo on the brand's ground). With photos also
sheet.png (1080 x 1920): the photos and the logo on black, without words of its own, for a tool that takes one first picture.
Prints which picture is where: the prompt has to say it.

Exit 0: done. 2: wrong usage, a missing package or a file that can't be read; nothing is written.
"""
import argparse
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))

GAP = 24  # black between two panels
STRIP = 300  # the height of the logo's panel on the sheet
MOST = 8


def stop(message) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(2)


def rows_of(count):
    """How many photos stand in each row: one photo has the whole width, small parts need the room."""
    return [1] * count if count < 3 else [2] * (count // 2) + [1] * (count % 2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make the brand's reference pictures for a video tool.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--brand", required=True)
    parser.add_argument("--line", default="")
    parser.add_argument("--card", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--photo", action="append", default=[])
    args = parser.parse_args(argv)
    if len(args.photo) > MOST:
        stop(f"{len(args.photo)} photos: a sheet holds at most {MOST}, or each one gets too small to copy.")
    needs = "This needs Pillow and a YAML reader ({}): run it with OMA's own python3."
    try:
        import oma_session
        oma_session.packages({"PIL": "pillow>=12,<14", "ruamel.yaml": "ruamel.yaml>=0.18,<0.20"})
        from PIL import Image, ImageOps
        from sv import brand, branding
    except ImportError as error:
        stop(needs.format(error))
    try:
        record = brand.load(args.brand)
    except ImportError as error:  # the record's reader is only looked for here
        stop(needs.format(error))
    except brand.NoBrand as error:
        stop(str(error))
    if not record.url:
        stop(f"{record.folder / 'config.yaml'} has no website url: the last card shows the address.")
    photos = []
    for file in args.photo:
        try:
            photos.append(ImageOps.exif_transpose(Image.open(file)).convert("RGBA"))
        except OSError as error:
            stop(f"{file} can't be read as a picture: {error}")
    args.folder.mkdir(parents=True, exist_ok=True)
    branding.card(record, args.line, args.card).save(args.folder / "card.png")
    logo = branding.plate(record)
    logo.save(args.folder / "logo.png")
    print(f"card.png: the last picture, with {record.name}'s logo, {record.url}" + (f' and "{args.line}"' if args.line else ""))
    print(f"logo.png: {branding.logo_of(record)[1]}")
    if photos:
        sheet = Image.new("RGB", (branding.W, branding.H), "#000000")
        rows, at, y = rows_of(len(photos)), 0, GAP
        height = (branding.H - STRIP - GAP * (len(rows) + 2)) // len(rows)
        for number, count in enumerate(rows, 1):
            width = (branding.W - GAP * (count + 1)) // count
            for column in range(count):
                photo = branding.within(photos[at], width, height)
                sheet.paste(photo.convert("RGB"), (GAP + column * (width + GAP) + (width - photo.width) // 2, y + (height - photo.height) // 2), photo.getchannel("A"))
                print(f"sheet.png, row {number}, {column + 1} from the left: {Path(args.photo[at]).name}")
                at += 1
            y += height + GAP
        small = branding.within(logo.convert("RGBA"), branding.W - 2 * GAP, STRIP)
        sheet.paste(small.convert("RGB"), ((branding.W - small.width) // 2, y))
        sheet.save(args.folder / "sheet.png")
        print(f"sheet.png, bottom row: the logo of {record.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
