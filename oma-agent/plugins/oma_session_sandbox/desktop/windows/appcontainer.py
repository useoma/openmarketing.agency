"""Programs that Windows itself closes in, without an administrator.

An AppContainer is refused every network, every other program and the person's files, except for what its token names. So the
folders don't get a rule for each session: each has one name of its own for reading and one for writing (a capability), which
stays on it, and a session's token has the names of those it may use. A job object holds all that a command starts, whatever
becomes of the program in between.

Not used: the stricter container (LPAC), in which Node can't listen on a port and Python has no asyncio, and a restricted
token, with which neither starts.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import msvcrt
import os
import string
import subprocess
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from ctypes import wintypes as w
from pathlib import Path

_kernel, _security, _profile, _user = (
    ctypes.WinDLL(name, use_last_error=True) for name in ("kernel32", "advapi32", "userenv", "user32"))


def _function(library: ctypes.WinDLL, name: str, result: type | None, *arguments: type):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments
    return function


class _Capability(ctypes.Structure):  # SID_AND_ATTRIBUTES
    _fields_ = [("sid", w.LPVOID), ("attributes", w.DWORD)]


class _Closed(ctypes.Structure):  # SECURITY_CAPABILITIES
    _fields_ = [("container", w.LPVOID), ("capabilities", ctypes.POINTER(_Capability)), ("count", w.DWORD), ("reserved", w.DWORD)]


class _Start(ctypes.Structure):  # STARTUPINFOEXW
    _fields_ = [("size", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                *((name, w.DWORD) for name in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")),
                ("show", w.WORD), ("more", w.WORD), ("reserved2", w.LPVOID), ("stdin", w.HANDLE), ("stdout", w.HANDLE),
                ("stderr", w.HANDLE), ("attributes", w.LPVOID)]


class _Made(ctypes.Structure):  # PROCESS_INFORMATION
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class _Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD), ("least", ctypes.c_size_t),
                ("most", ctypes.c_size_t), ("processes", w.DWORD), ("affinity", ctypes.c_size_t), ("priority", w.DWORD),
                ("scheduling", w.DWORD), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


class _Used(ctypes.Structure):  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    _fields_ = [("times", ctypes.c_int64 * 4), ("faults", w.DWORD), ("total", w.DWORD), ("active", w.DWORD), ("ended", w.DWORD)]


class _Trustee(ctypes.Structure):
    _fields_ = [("multiple", w.LPVOID), ("operation", w.DWORD), ("form", w.DWORD), ("type", w.DWORD), ("sid", w.LPVOID)]


class _Access(ctypes.Structure):  # EXPLICIT_ACCESSW
    _fields_ = [("rights", w.DWORD), ("mode", w.DWORD), ("inherit", w.DWORD), ("trustee", _Trustee)]


class Security(ctypes.Structure):  # SECURITY_ATTRIBUTES
    _fields_ = [("size", w.DWORD), ("descriptor", w.LPVOID), ("inherit", w.BOOL)]


_ULONG_PTR = ctypes.c_size_t
_CloseHandle = _function(_kernel, "CloseHandle", w.BOOL, w.HANDLE)
_LocalFree = _function(_kernel, "LocalFree", w.LPVOID, w.LPVOID)
_InitList = _function(_kernel, "InitializeProcThreadAttributeList", w.BOOL, w.LPVOID, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t))
_SetAttribute = _function(_kernel, "UpdateProcThreadAttribute", w.BOOL, w.LPVOID, w.DWORD, _ULONG_PTR, w.LPVOID, ctypes.c_size_t, w.LPVOID, w.LPVOID)
_EndList = _function(_kernel, "DeleteProcThreadAttributeList", None, w.LPVOID)
_CreateProcess = _function(_kernel, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL, w.DWORD, w.LPVOID,
                           w.LPCWSTR, ctypes.POINTER(_Start), ctypes.POINTER(_Made))
_Resume = _function(_kernel, "ResumeThread", w.DWORD, w.HANDLE)
_EndProcess = _function(_kernel, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
_OpenToken = _function(_security, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
_AskToken = _function(_security, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPDWORD)
_Wait = _function(_kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
_CreateMutex = _function(_kernel, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
_ReleaseMutex = _function(_kernel, "ReleaseMutex", w.BOOL, w.HANDLE)
_ExitCode = _function(_kernel, "GetExitCodeProcess", w.BOOL, w.HANDLE, w.LPDWORD)
_Duplicate = _function(_kernel, "DuplicateHandle", w.BOOL, w.HANDLE, w.HANDLE, w.HANDLE, ctypes.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD)
_Self = _function(_kernel, "GetCurrentProcess", w.HANDLE)
_CreateJob = _function(_kernel, "CreateJobObjectW", w.HANDLE, w.LPVOID, w.LPCWSTR)
_SetJob = _function(_kernel, "SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
_AskJob = _function(_kernel, "QueryInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPDWORD)
_EndJob = _function(_kernel, "TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)
_DeriveContainer = _function(_profile, "DeriveAppContainerSidFromAppContainerName", ctypes.c_long, w.LPCWSTR, ctypes.POINTER(w.LPVOID))
_CreateContainer = _function(_profile, "CreateAppContainerProfile", ctypes.c_long, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD,
                             ctypes.POINTER(w.LPVOID))
_DeleteContainer = _function(_profile, "DeleteAppContainerProfile", ctypes.c_long, w.LPCWSTR)
_SidText = _function(_security, "ConvertSidToStringSidW", w.BOOL, w.LPVOID, ctypes.POINTER(w.LPWSTR))
_TextSid = _function(_security, "ConvertStringSidToSidW", w.BOOL, w.LPCWSTR, ctypes.POINTER(w.LPVOID))
_Descriptor = _function(_security, "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD,
                        ctypes.POINTER(w.LPVOID), w.LPVOID)
_GetAccess = _function(_security, "GetNamedSecurityInfoW", w.DWORD, w.LPCWSTR, ctypes.c_int, w.DWORD, w.LPVOID, w.LPVOID,
                       ctypes.POINTER(w.LPVOID), w.LPVOID, ctypes.POINTER(w.LPVOID))
_SetAccess = _function(_security, "SetNamedSecurityInfoW", w.DWORD, w.LPWSTR, ctypes.c_int, w.DWORD, w.LPVOID, w.LPVOID, w.LPVOID, w.LPVOID)
_Merge = _function(_security, "SetEntriesInAclW", w.DWORD, w.ULONG, ctypes.POINTER(_Access), w.LPVOID, ctypes.POINTER(w.LPVOID))
_CreateDesktop = _function(_user, "CreateDesktopW", w.HANDLE, w.LPCWSTR, w.LPVOID, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID)
_CloseDesktop = _function(_user, "CloseDesktop", w.BOOL, w.HANDLE)
_AskLetter = _function(_kernel, "QueryDosDeviceW", w.DWORD, w.LPCWSTR, w.LPWSTR, w.DWORD)
_SetLetter = _function(_kernel, "DefineDosDeviceW", w.BOOL, w.DWORD, w.LPCWSTR, w.LPCWSTR)
_Entry = _function(_security, "GetAce", w.BOOL, w.LPVOID, w.DWORD, ctypes.POINTER(w.LPVOID))
_Equal = _function(_security, "EqualSid", w.BOOL, w.LPVOID, w.LPVOID)

READ, WRITE = 0x1200A9, 0x1301FF  # read and run; that, and change and delete. Never the right to change who may do what
PASS = 0x1200A0  # of a folder: that it is there, and what is in it when one has the right for that. Not the names in it
_INHERIT, _ONLY_BELOW = 0x3, 0x8  # all that is in the folder, and will be. And not the folder itself
DELETE = 0x10000
_GONE, _STILL = 0, 0x102
KILLED = -1073741510  # how a program ended that its group was ended with: as after Ctrl+C
_THERE = 0x800700B7


def failed(what: str) -> OSError:
    error = ctypes.WinError(ctypes.get_last_error())
    error.filename = what
    return error


def _text(sid: int | None) -> str:
    said = w.LPWSTR()
    if not _SidText(sid, ctypes.byref(said)):
        raise failed("a name of Windows")
    try:
        return str(said.value)
    finally:
        _LocalFree(ctypes.cast(said, w.LPVOID))


@functools.cache
def _sid(text: str) -> ctypes.c_void_p:
    """Kept for as long as this process runs: what was started with it, and lists of access, point to it."""
    sid = w.LPVOID()
    if not _TextSid(text, ctypes.byref(sid)):
        raise failed("a name of Windows")
    return sid


def container(name: str) -> str:
    """The identity of the container *name*, made when it isn't there. Windows keeps a few words about it until ``forget``."""
    sid = w.LPVOID()
    code = _CreateContainer(name, name, name, None, 0, ctypes.byref(sid)) & 0xFFFFFFFF
    if code == _THERE:
        code = _DeriveContainer(name, ctypes.byref(sid)) & 0xFFFFFFFF
    if code:
        raise OSError(f"Windows made no container ({code:#x})")
    return _text(sid.value)


def forget(name: str) -> bool:
    """Whether nothing is left of the container *name*. What still runs in it stays closed in."""
    return _DeleteContainer(name) == 0


def capability(name: str) -> str:
    """The same words as ``DeriveCapabilitySidsFromName``, which Windows has for every name, its own ones too."""
    digest = hashlib.sha256(name.upper().encode("utf-16-le")).digest()
    return "S-1-15-3-1024-" + "-".join(str(int.from_bytes(digest[at:at + 4], "little")) for at in range(0, 32, 4))


def _entries(acl: w.LPVOID) -> Iterator[tuple[int, int, int]]:
    """Flags, rights and where the name begins, of each entry that allows something."""
    count = ctypes.cast(acl, ctypes.POINTER(w.WORD))[2] if acl else 0
    for number in range(count):
        entry = w.LPVOID()
        if _Entry(acl, number, ctypes.byref(entry)) and entry.value:
            head = ctypes.cast(entry, ctypes.POINTER(ctypes.c_ubyte))
            if head[0] == 0:  # ACCESS_ALLOWED_ACE
                yield head[1], ctypes.cast(entry, ctypes.POINTER(w.DWORD))[1], entry.value + 8


@contextmanager
def _list(path: str) -> Iterator[w.LPVOID]:
    """Who may do what with *path*."""
    acl, descriptor = w.LPVOID(), w.LPVOID()
    if code := _GetAccess(path, 1, 4, None, None, ctypes.byref(acl), None, ctypes.byref(descriptor)):
        raise ctypes.WinError(code)
    try:
        yield acl
    finally:
        _LocalFree(descriptor)


def allowed(path: str, name: str) -> bool:
    """Whether the holders of *name* may do anything with *path* itself."""
    with _list(path) as acl:
        return any(has & _ONLY_BELOW == 0 and _Equal(sid, _sid(name)) for has, _, sid in _entries(acl))


_EVERY_CONTAINER = "S-1-15-2-1"


@functools.cache
def nul_is_open() -> bool:
    """Whether a container may use ``NUL``. Only the newest versions of Windows allow it, and git and uv can't start without."""
    try:
        return allowed("\\\\.\\NUL", _EVERY_CONTAINER)
    except OSError:
        return False


@contextmanager
def _alone() -> Iterator[None]:
    """One at a time for all of the person's programs: who writes a list while another one changes it undoes that change, and
    the rights reach the last file of a folder some seconds after the folder."""
    mutex = _CreateMutex(None, False, "Local\\OMA rights of sessions")
    if not mutex:
        raise failed("rights to a folder")
    try:
        if _Wait(mutex, 120_000) not in (0, 0x80):  # the second: its last holder has died
            raise OSError(0, "Another program of OMA still changes the rights to its folders")
        try:
            yield
        finally:
            _ReleaseMutex(mutex)
    finally:
        _CloseHandle(mutex)


def allow(path: Path | str, rights: int, name: str, *, itself: bool = True, below: bool = True, again: bool = False) -> None:
    """Let the holders of *name* use *path* *itself*, and with *below* all that is in it. Nothing happens when they may already:
    on a folder with many files that is much faster. *again* gives the rights to those files all the same. Nobody can be refused
    like this: Windows doesn't look at that for a container."""
    path, sid = str(path), _sid(name)
    flags = (_INHERIT if below and os.path.isdir(path) else 0) | (0 if itself else _ONLY_BELOW)
    with _alone(), _list(path) as acl:
        if not again and any(has & (_INHERIT | _ONLY_BELOW) == flags and given & rights == rights and _Equal(holder, sid)
                             for has, given, holder in _entries(acl)):
            return
        merged = w.LPVOID()
        if code := _Merge(1, _Access(rights, 1, flags, _Trustee(None, 0, 0, 0, sid)), acl, ctypes.byref(merged)):
            raise ctypes.WinError(code)
        try:
            if code := _SetAccess(path, 1, 4, None, None, merged, None):
                raise ctypes.WinError(code)
        finally:
            _LocalFree(merged)


def _only_for(*names: str) -> Security:
    """For something new: only this person, and the holders of *names*, whom Windows otherwise doesn't let touch it."""
    rules = "".join(f"(A;;GA;;;{name})" for name in names)
    descriptor = w.LPVOID()
    # The last part lets a container reach it at all: they are below everything else.
    if not _Descriptor(f"D:P(A;;GA;;;{me()})(A;;GA;;;SY){rules}S:(ML;;NW;;;LW)", 1, ctypes.byref(descriptor), None):
        raise failed("who may use it")
    return Security(ctypes.sizeof(Security), descriptor, False)


def _token(process: int, what: int) -> ctypes.Array[ctypes.c_char]:
    """What Windows says about who *process* is."""
    token, size = w.HANDLE(), w.DWORD()
    if not _OpenToken(process, 8, ctypes.byref(token)):
        raise failed("who runs a program")
    try:
        _AskToken(token, what, None, 0, ctypes.byref(size))
        room = ctypes.create_string_buffer(size.value)
        if not _AskToken(token, what, room, size, ctypes.byref(size)):
            raise failed("who runs a program")
        return room
    finally:
        _CloseHandle(token)


@functools.cache
def me() -> str:
    """The person who runs this process."""
    room = _token(_Self(), 1)  # the name is in it, so it must stay until that is read
    return _text(ctypes.cast(room, ctypes.POINTER(w.LPVOID))[0])


def holds(process: int, name: str) -> bool:
    """Whether Windows itself says that *process* is closed in, in the container with that identity."""
    room = _token(process, 31)
    sid = ctypes.cast(room, ctypes.POINTER(w.LPVOID))[0]
    return bool(sid) and _text(sid) == name


class Desktop:
    """A screen that nobody sees, for the windows of closed in programs. So none comes up before the person, and none of theirs
    can be looked at."""

    def __init__(self, name: str, *holders: str) -> None:
        self.name = f"WinSta0\\{name}"
        self._handle = _CreateDesktop(name, None, None, 0, 0x1FF, ctypes.byref(_only_for(*holders)))
        if not self._handle:
            raise failed("a screen of its own")

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle:
            _CloseDesktop(handle)


class Job:
    """A group of programs. Whatever one of them starts is in it too, and none can leave. With *apart*, they have no clipboard
    and can't touch the windows, the settings or the session of the person. Windows allows that for the outermost group only."""

    def __init__(self, *, memory: int = 0, programs: int = 0, apart: bool = False) -> None:
        self._handle = _CreateJob(None, None)
        if not self._handle:
            raise failed("a group of programs")
        limits = _Limits(flags=0x2000 | (0x200 if memory else 0) | (0x8 if programs else 0), processes=programs, job_memory=memory)
        # Flag 0x2000: they end when nobody has the job any more, so also when OMA itself is gone.
        if not _SetJob(self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)) or (
                apart and not _SetJob(self._handle, 4, ctypes.byref(w.DWORD(0xFF)), 4)):
            error = failed("a group of programs")
            self.close()
            raise error

    @property
    def handle(self) -> int:
        if not self._handle:
            raise OSError("This session has ended")
        return self._handle

    def alive(self) -> int:
        """How many of its programs run."""
        used = _Used()
        if not self._handle:
            return 0
        if not _AskJob(self._handle, 1, ctypes.byref(used), ctypes.sizeof(used), None):
            raise failed("a group of programs")
        return used.active

    def wait_empty(self, seconds: float = 5.0) -> bool:
        """Whether none of them runs any more, after up to *seconds*."""
        give_up = time.monotonic() + seconds
        while self.alive():
            if time.monotonic() > give_up:
                return False
            time.sleep(0.01)
        return True

    def end(self) -> None:
        if self._handle:
            _EndJob(self._handle, KILLED & 0xFFFFFFFF)

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle:
            _CloseHandle(handle)


class Process:
    def __init__(self, handle: int, pid: int) -> None:
        self._handle, self.pid = handle, pid

    def wait(self, timeout: float | None = None) -> int | None:
        """How it ended, or None while it runs."""
        if _Wait(self._handle, 0xFFFFFFFF if timeout is None else max(0, int(timeout * 1000))) == _STILL:
            return None
        code = w.DWORD()
        _ExitCode(self._handle, ctypes.byref(code))
        return ctypes.c_int32(code.value).value

    def __del__(self) -> None:
        with suppress(Exception):
            _CloseHandle(self._handle)


def start(argv: Sequence[str], environment: Mapping[str, str], folder: str, files: Sequence[int], *,
          container: str, capabilities: Sequence[str], jobs: Sequence[Job], line: str | None = None,
          extra: Sequence[int] = (), desktop: str | None = None) -> Process:
    """Start *argv* closed in. *files* are its input, output and errors, and *extra* others that it gets, by their number here
    (``os.pipe`` and ``open`` give such numbers). It is in *jobs*, the outer one first, before it runs."""
    names = (_Capability * len(capabilities))(*(_Capability(_sid(name), 4) for name in capabilities))
    closed = _Closed(_sid(container), names if capabilities else None, len(capabilities), 0)
    made, size, shared = _Made(), ctypes.c_size_t(), []
    try:
        for file in (*files, *extra):  # copies, which only this one program inherits
            copy = w.HANDLE()
            if not _Duplicate(_Self(), msvcrt.get_osfhandle(file), _Self(), ctypes.byref(copy), 0, True, 2):
                raise failed(argv[0])
            shared.append(copy.value)
        _InitList(None, 3, 0, ctypes.byref(size))
        room = ctypes.create_string_buffer(size.value)
        if not _InitList(room, 3, 0, ctypes.byref(size)):
            raise failed(argv[0])
        try:
            handles = (w.HANDLE * len(shared))(*shared)
            groups = (w.HANDLE * len(jobs))(*(job.handle for job in jobs))
            for what, value in ((0x20009, closed), (0x20002, handles), (0x2000D, groups)):
                if not _SetAttribute(room, 0, what, ctypes.byref(value), ctypes.sizeof(value), None, None):
                    raise failed(argv[0])
            asked = _Start(size=ctypes.sizeof(_Start), desktop=desktop, flags=0x100, stdin=shared[0], stdout=shared[1], stderr=shared[2],
                           attributes=ctypes.cast(room, w.LPVOID))
            words = {name.upper(): f"{name}={value}" for name, value in environment.items()}
            block = ctypes.create_unicode_buffer("\0".join(words[name] for name in sorted(words)) + "\0\0")
            text = ctypes.create_unicode_buffer(line if line is not None else subprocess.list2cmdline(argv))
            # No window, an environment in Unicode, the list above, and it waits.
            if not _CreateProcess(argv[0], text, None, None, True, 0x08000000 | 0x400 | 0x80000 | 0x4, block, folder,
                                  ctypes.byref(asked), ctypes.byref(made)):
                raise failed(argv[0])
        finally:
            _EndList(room)
    finally:
        for handle in shared:
            _CloseHandle(handle)
    process = Process(made.process, made.pid)
    try:
        if not holds(made.process, container):
            _EndProcess(made.process, 1)
            raise OSError("Windows doesn't confirm that the program is closed in, so it did not run")
        _Resume(made.thread)
    finally:
        _CloseHandle(made.thread)
    return process


# --- a letter for a folder. PowerShell and Node look at every folder above the one they work in, and a container is refused
# those of the person. So OMA's own folder has a drive of its own, which every program of this person sees.
def _leads_to(letter: str) -> str | None:
    room = ctypes.create_unicode_buffer(1024)
    return room.value if _AskLetter(f"{letter}:", room, len(room)) else None


def letter(folder: Path, liked: str = "O") -> str:
    """The drive that is *folder*, such as ``O:``. Made when there is none, and it stays until ``no_letter``, the end of the
    person's session with Windows or a restart."""
    target = f"\\??\\{folder}"
    letters = (liked, *reversed([name for name in string.ascii_uppercase[3:] if name != liked]))
    found = {name: _leads_to(name) for name in letters}
    for name, there in found.items():
        if there is not None and there.casefold() == target.casefold():
            return f"{name}:"
    for name, there in found.items():
        if there is None and not os.path.exists(f"{name}:\\"):
            # Not the message about it to all other programs (8), and the path as it is (1).
            if not _SetLetter(8 | 1, f"{name}:", target):
                raise failed("a drive for OMA's folder")
            if _leads_to(name) == target:
                return f"{name}:"
            _SetLetter(8 | 1 | 2 | 4, f"{name}:", target)  # another program was faster: take back only ours
    raise OSError("Windows has no free drive letter for OMA's folder")


def no_letter(folder: Path) -> None:
    target = f"\\??\\{folder}"
    for name in string.ascii_uppercase:
        if (there := _leads_to(name)) is not None and there.casefold() == target.casefold():
            _SetLetter(8 | 1 | 2 | 4, f"{name}:", there)
