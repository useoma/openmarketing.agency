"""Every Python of a session on Windows loads this at its start, through ``PYTHONPATH``. In a container, five things of Python
need another way:

- A temporary folder gets mode 0o700, and on Windows that leaves only the person's own account a right to it. A program in a
  container needs one for the container too, so it could not use the folder it just made. What such a folder gets without the
  mode is right: the rights of the session's ``TEMP``, which no other session has.
- Most versions of Windows don't tell a container the real name of a file with its drive. They do tell where it is on the disk,
  and so where it is on the session's own drive. That is the answer here on every version.
- Two programs can talk through a pipe with a name only when it is one of the container's own.
- Most versions of Windows close ``NUL`` to containers. The session has one of its own (``nothing.py``).
- A program that starts another Python may take ``PYTHONPATH`` away from it, as ``venv`` and ``pip`` do. It gets this file again.
"""

import ntpath
import os
import sys

import _winapi

_DRIVE, _FOLDER = os.environ.get("OMA_DRIVE", ""), os.environ.get("OMA_DRIVE_FOLDER", "")
_HERE = os.path.dirname(os.path.abspath(__file__))
_PIPES, _OWN = "\\\\.\\pipe\\", "\\\\.\\pipe\\LOCAL\\"
_NOTHING = f"{_OWN}oma-nothing"
_REFUSED = 5

_mkdir, _final, _create_process = os.mkdir, ntpath._getfinalpathname, _winapi.CreateProcess  # ty: ignore[unresolved-attribute]


def mkdir(path, mode=0o777, *, dir_fd=None):
    _mkdir(path, 0o777 if mode == 0o700 else mode, dir_fd=dir_fd)


def _below(path, folder):
    """What is left of *path* after *folder*, or None when it is somewhere else."""
    rest = path[len(folder):]
    return rest if folder and os.path.normcase(path[:len(folder)]) == os.path.normcase(folder) and rest[:1] in ("", "\\") else None


def _on_disk(path):
    """Such as ``\\Device\\HarddiskVolume3\\Users\\...``. None while Python loads ``ctypes``: that asks for a real name itself."""
    import ctypes  # only for the few programs that ask

    if not hasattr(ctypes, "WinDLL"):
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    file = ctypes.c_void_p(kernel.CreateFileW(path, 0, 7, None, 3, 0x02000000, None))  # all may share it, and it may be a folder
    if file.value == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        name = ctypes.create_unicode_buffer(32768)
        if not kernel.GetFinalPathNameByHandleW(file, name, len(name), 2):
            raise ctypes.WinError(ctypes.get_last_error())
        return name.value
    finally:
        kernel.CloseHandle(file)


def final_name(path):
    try:
        found = _final(path)
        rest = _below(found, f"\\\\?\\{_FOLDER}") if _FOLDER else None
    except OSError as error:
        if error.winerror != _REFUSED or not _DRIVE:
            raise
        there = _on_disk(path)
        rest = there and _below(there, _on_disk(f"{_DRIVE}\\").rstrip("\\"))
        if rest is None:
            raise
    return found if rest is None else f"\\\\?\\{_DRIVE}{rest or os.sep}"


def _own_pipe(work):
    def call(name, *rest):
        if isinstance(name, str) and _starts(name, _PIPES) and not _starts(name, _OWN):
            name = _OWN + name[len(_PIPES):]
        return work(name, *rest)

    return call


def _starts(name, begin):
    return name[:len(begin)].lower() == begin.lower()


def create_process(program, words, process, thread, inherit, flags, environment, *rest):
    given = os.environ if environment is None else environment
    folders = [folder for folder in given.get("PYTHONPATH", "").split(os.pathsep) if folder]
    if _HERE not in folders:
        environment = {**given, "PYTHONPATH": os.pathsep.join([_HERE, *folders])}
    return _create_process(program, words, process, thread, inherit, flags, environment, *rest)


try:
    os.close(os.open("NUL", os.O_RDWR))
except PermissionError:
    os.devnull = ntpath.devnull = _NOTHING
os.mkdir = mkdir  # ty: ignore[invalid-assignment]  # that is the point of all these
ntpath._getfinalpathname = final_name  # ty: ignore[unresolved-attribute]
_winapi.CreateProcess = create_process  # ty: ignore[invalid-assignment]
for _name in ("CreateNamedPipe", "CreateFile", "WaitNamedPipe"):
    setattr(_winapi, _name, _own_pipe(getattr(_winapi, _name)))

# There may be another file of this name behind this one: ``pip`` has one for what it builds.
if __name__ == "sitecustomize":
    _places, _ours = sys.path[:], sys.modules.pop(__name__)
    sys.path[:] = [folder for folder in _places if os.path.normcase(folder) != os.path.normcase(_HERE)]
    try:
        import sitecustomize
    except ImportError as error:
        if error.name != "sitecustomize":
            raise
    finally:
        sys.modules[__name__] = _ours
