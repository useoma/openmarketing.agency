"""Which commands make a video. Their headless browser is part of the same command, so it needs no rule of its own."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePath

_PROGRAMS = frozenset({"ffmpeg", "hyperframes", "remotion"})
_PACKAGES = frozenset({"hyperframes", "remotion", "@hyperframes", "@remotion"})
# OMA's own kits: cinetic, product-video and clip-make.
_SCRIPTS = frozenset({"frames.mjs", "render.mjs", "render.py"})
_RECORDERS = frozenset({"capture.mjs"})  # openscreen-capture; the tutorial kit records with Playwright
# Playwright's own ffmpeg. It runs only while Playwright films, so it also tells of a script that OMA doesn't know.
_RECORDING_PROGRAMS = frozenset({"ffmpeg-mac", "ffmpeg-linux", "ffmpeg-win64"})
_RUNNERS = ("node", "bun", "npx", "npm", "python")
_BEFORE_THE_PROGRAM = frozenset({"--", "-c", "-e", "--eval", "-m", "-u", "-y", "--yes"})  # the next word is what runs
_BEFORE_A_HELPER = frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader", "--preload"})  # the next word only helps it
_SCRIPT = frozenset({".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".py"})


def is_render(arguments: list[str]) -> bool:
    if not arguments:
        return False
    program = _name(arguments[0])
    if program in _PROGRAMS:
        return True
    return program.startswith(_RUNNERS) and any(_names_a_render(word) for word in _leading(arguments[1:]))


def is_recording(arguments: list[str]) -> bool:
    """It films a page as it moves, so time that it stands still would be missing in the film. It is never frozen."""
    if not arguments:
        return False
    program = _name(arguments[0])
    return program in _RECORDING_PROGRAMS or program.startswith(_RUNNERS) and any(
        PurePath(word).name in _RECORDERS or not {"playwright", "@playwright"}.isdisjoint(PurePath(word).parts)
        for word in _leading(arguments[1:]))


def _leading(words: list[str]) -> Iterable[str]:
    """The script or package a runner starts. What follows belongs to the script, and what comes before is options.

    The word after an option can be its value, as in ``node -C dev render.mjs``, so then the next one counts too.
    """
    option = ""
    for word in words:
        if word.startswith("-"):
            option = word
            continue
        if option not in _BEFORE_A_HELPER:
            yield word
            if PurePath(word).suffix in _SCRIPT or word not in ("exec", "run", "x") and (
                    not option or "=" in option or option in _BEFORE_THE_PROGRAM):
                return
        option = ""


def _names_a_render(word: str) -> bool:
    path = PurePath(word.split("@latest")[0])
    return path.name in _SCRIPTS or _name(word) in _PROGRAMS or not _PACKAGES.isdisjoint(path.parts)


def _name(word: str) -> str:
    return PurePath(word).name.lower().removesuffix(".exe").split("@")[0]
