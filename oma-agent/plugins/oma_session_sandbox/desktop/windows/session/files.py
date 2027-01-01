"""The files of a session, for OMA's file tools: files.py

It runs in the session's container, so it sees and changes just what the session's commands can. OMA's own process doesn't
open these files itself: a program of the session could put a link in the way.

Each question is a line of JSON and then ``size`` bytes, and so is each answer. An ``errno`` in the answer says what failed."""

import fnmatch
import hashlib
import json
import os
import secrets
import stat
import sys
import time

CHUNK = 1 << 20
BEGIN = 1000  # bytes that show whether a file is a text
TRIES = 10  # another program, such as a virus scanner, may have a file open for a moment


def kind(path):
    """``file``, ``folder``, ``missing`` or ``other``, and its ``os.stat``. A link that leads nowhere is ``other``."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return ("other" if os.path.lexists(path) else "missing"), None
    return "file" if stat.S_ISREG(info.st_mode) else "folder" if stat.S_ISDIR(info.st_mode) else "other", info


def look(words, _):
    found, info = kind(words["path"])
    return {"kind": found, "bytes": info.st_size if info else 0, "changed": info.st_mtime if info else 0.0}, b""


def many(words, _):
    """When each of the files changed last. None for one that isn't there."""
    def changed(path):
        try:
            return os.stat(path).st_mtime
        except OSError:
            return None

    return {"changed": [changed(path) for path in words["paths"]]}, b""


def read(words, _):
    if kind(words["path"])[0] == "other":
        raise OSError(22, "Not a regular file")
    with open(words["path"], "rb") as file:
        file.seek(words["at"])
        return {}, file.read(words["most"])


def page(words, _):
    """Lines *first* to *last* of a text, each cut after *cut* bytes and with the line end of Linux. Before them comes how the
    file begins. ``newlines`` and ``ended`` are about the whole file."""
    found, info = kind(words["path"])
    if found != "file":
        return {"kind": found}, b""
    lines, kept, number, last = [], b"", 1, b""
    with open(words["path"], "rb") as file:
        begin = file.read(BEGIN)
        said = {"kind": found, "bytes": info.st_size, "begin": len(begin), "newlines": 0, "ended": False}
        if b"\0" in begin:
            return said, begin
        file.seek(0)
        while number <= words["last"] and (part := file.readline(CHUNK)):
            last = part[-1:]
            if number >= words["first"]:
                kept += part[:max(0, words["cut"] - len(kept))]
            if last == b"\n":
                if number >= words["first"]:
                    lines.append(kept.removesuffix(b"\n").removesuffix(b"\r") + b"\n")
                kept, number = b"", number + 1
        if kept:
            lines.append(kept + b"\n")
        newlines = number - 1
        while part := file.read(CHUNK):
            newlines, last = newlines + part.count(b"\n"), part[-1:]
    return said | {"newlines": newlines, "ended": last == b"\n"}, begin + b"".join(lines)


def digest(words, _):
    if kind(words["path"])[0] == "other":
        raise OSError(22, "Not a regular file")
    with open(words["path"], "rb") as file:
        return {"sha256": hashlib.file_digest(file, "sha256").hexdigest()}, b""


def names(words, _):
    found = sorted(os.listdir(words["path"]))
    return {"names": found[:words["most"]], "all": len(found)}, b""


def folders(words, _):
    """The folders in *path*, at any depth, with a name like *pattern*. Hidden ones are left out with all that is in them."""
    found, until = [], time.monotonic() + words["seconds"]
    for folder, inner, _files in os.walk(words["path"]):
        inner[:] = [name for name in inner if not name.startswith(".")]
        found += [os.path.join(folder, name) for name in inner if fnmatch.fnmatchcase(name, words["pattern"])]
        if len(found) >= words["most"] or time.monotonic() > until:
            return {"folders": found[:words["most"]], "all": False}, b""
    return {"folders": found, "all": True}, b""


def again(work):
    for turn in range(TRIES):
        try:
            return work()
        except PermissionError:
            if turn == TRIES - 1:
                raise
            time.sleep(0.05)


def write(words, body):
    """All of it or nothing: the new text is whole beside the old one before it takes its place. A file that the session may
    change but not replace, as its folder isn't the session's, is written in place."""
    path = os.path.realpath(words["path"]) if os.path.islink(words["path"]) else words["path"]
    if kind(path)[0] not in {"file", "missing"}:
        raise OSError(22, "Not a regular file")
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    new = os.path.join(folder, f".hermes-tmp.{secrets.token_hex(6)}")
    try:
        file = open(new, "xb")
    except PermissionError:
        if not os.path.exists(path):
            raise
        with open(path, "r+b") as file:
            file.write(body)
            file.truncate()
        return {}, b""
    try:
        with file:
            file.write(body)
        again(lambda: os.replace(new, path))
    except BaseException:
        os.unlink(new)
        raise
    return {}, b""


def move(words, _):
    """As ``mv``: into a folder that is there, or to the new name."""
    target = words["to"]
    if os.path.isdir(target) and not os.path.samefile(words["path"], target):
        target = os.path.join(target, os.path.basename(words["path"].rstrip("\\/")))
    import shutil  # only here: it takes a while to load

    os.replace(words["path"], target) if os.path.isfile(target) else shutil.move(words["path"], target)
    return {}, b""


def folder(words, _):
    os.makedirs(words["path"], exist_ok=True)
    return {}, b""


def delete(words, _):
    path = words["path"]
    if not words["tree"]:
        again(lambda: os.unlink(path))
    elif kind(path)[0] == "folder" and not os.path.islink(path) and not os.path.isjunction(path):
        import shutil

        again(lambda: shutil.rmtree(path))
    elif os.path.lexists(path):
        again(lambda: os.unlink(path))
    return {}, b""


def real(words, _):
    return {"path": os.path.realpath(words["path"], strict=True)}, b""


DO = {work.__name__: work for work in (look, many, read, page, digest, names, folders, write, folder, move, delete, real)}


def serve(source, sink):
    while line := source.readline():
        words = json.loads(line)
        body = source.read(words["size"])
        try:
            said, body = DO[words["do"]](words, body)
        except OSError as error:
            said, body = {"errno": error.errno or 5, "error": error.strerror or str(error)}, b""
        except ValueError as error:  # a name that can't be one
            said, body = {"errno": 22, "error": str(error)}, b""
        sink.write(json.dumps(said | {"size": len(body)}).encode() + b"\n" + body)
        sink.flush()


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "preload"))
    import sitecustomize  # ty: ignore[unresolved-import]  # what Python does with files, as it works in a container

    serve(sys.stdin.buffer, sys.stdout.buffer)
