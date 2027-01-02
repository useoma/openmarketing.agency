"""Mark a finished MP4 as made with AI, in the file itself, so that a platform that reads the mark can label the post.

Usage:
  python3 -I mark_ai.py VIDEO.mp4 [--edited]

It adds the IPTC "Digital Source Type" as XMP, the signal that Meta names for its own label. Picture and sound stay as they
are, byte for byte, and nothing is seen in the video. --edited is for a film of real clips with generated ones between them;
without it the film counts as generated. Run it last: every later ffmpeg step drops the mark. A second run changes nothing.
Exit 0: marked. 2: not a finished MP4, or wrong usage; nothing is written. Standard library only.
"""
import argparse
from pathlib import Path
import sys

XMP = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")  # the box that holds XMP in an MP4
SOURCE = "http://cv.iptc.org/newscodes/digitalsourcetype/"
PACKET = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" Iptc4xmpExt:DigitalSourceType="{kind}"/>
</rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>"""


def boxes(path):
    """(kind, start, size) of each part of the file. Raises ValueError when it is no whole MP4."""
    found, at, end = [], 0, path.stat().st_size
    with path.open("rb") as file:
        while at < end:
            file.seek(at)
            head = file.read(16)
            size, kind = int.from_bytes(head[:4], "big"), head[4:8]
            if size == 1:
                size = int.from_bytes(head[8:16], "big")
            elif size == 0:  # "to the end of the file": nothing can stand after it
                raise ValueError("its last part has no length")
            if len(head) < 8 or size < 8 or at + size > end:
                raise ValueError("it is cut off or no MP4")
            found.append((kind, at, size))
            at += size
    if {b"ftyp", b"moov", b"mdat"} - {kind for kind, _, _ in found}:
        raise ValueError("it is no finished MP4")
    return found


def mark(path, kind):
    """Put the mark at the end of the file. False when the file has one already."""
    with path.open("r+b") as file:
        for box, at, size in boxes(path):
            if box == b"uuid":
                file.seek(at + 8)
                if b"DigitalSourceType" in file.read(size - 8):
                    return False
        body = XMP + PACKET.format(kind=SOURCE + kind).encode("utf-8")
        file.seek(0, 2)
        file.write((len(body) + 8).to_bytes(4, "big") + b"uuid" + body)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mark a finished MP4 as made with AI, in the file itself.")
    parser.add_argument("video", type=Path)
    parser.add_argument("--edited", action="store_true", help="real clips with generated ones between them")
    args = parser.parse_args(argv)
    try:
        new = mark(args.video, "compositeWithTrainedAlgorithmicMedia" if args.edited else "trainedAlgorithmicMedia")
    except (OSError, ValueError) as error:
        print(f"{args.video} was not marked: {error}", file=sys.stderr)
        return 2
    print(f"{args.video} is marked as made with AI." if new else f"{args.video} has its mark already.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
