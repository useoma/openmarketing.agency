"""``NUL`` for the Python and Node of a session, where Windows closes the real one to containers (most versions do).

It is a pipe of the container's own. All that is written to it is gone, and who reads gets the end at once. Python and Node use
it instead (``preload``). Other programs ask Windows for ``NUL`` itself, so git and uv can't run there."""

import asyncio
import ctypes
import os
from asyncio import windows_utils
from concurrent.futures import ThreadPoolExecutor

import _winapi

NAME = "\\\\.\\pipe\\LOCAL\\oma-nothing"
READY = 64  # so many can open it at the same moment
ENDS = 4  # then it is closed: some programs ask again and again until it is
_ANY_NUMBER, _BOTH_WAYS, _MESSAGES, _LATER = 255, 3, 4, 0x40000000  # only in a pipe of messages can one be empty
_THREADS = 1000


def closed():
    try:
        os.close(os.open("NUL", os.O_RDWR))
    except PermissionError:
        return True
    return False


async def serve(name=NAME):
    """Until it is cancelled."""
    loop, threads = asyncio.get_running_loop(), ThreadPoolExecutor(_THREADS)
    flush = ctypes.WinDLL("kernel32").FlushFileBuffers
    flush.argtypes = [ctypes.c_void_p]
    proactor = loop._proactor  # ty: ignore[unresolved-attribute]  # the loop of Windows, which alone can wait for pipes
    used = set()

    async def door():
        while True:
            pipe = windows_utils.PipeHandle(_winapi.CreateNamedPipe(name, _BOTH_WAYS | _LATER, _MESSAGES, _ANY_NUMBER, 65536, 65536, 0, 0))
            await proactor.accept_pipe(pipe)
            used.add(task := loop.create_task(one(pipe)))
            task.add_done_callback(used.discard)

    async def one(pipe):
        tasks = [loop.create_task(take(pipe)), loop.create_task(say_end(pipe))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        tasks[0].cancel()
        await asyncio.wait(tasks[:1])
        pipe.close()  # also ends the wait of the other one
        await asyncio.wait(tasks)

    async def take(pipe):
        try:
            while True:
                if not await proactor.recv(pipe, 65536):
                    _winapi.PeekNamedPipe(pipe.handle)  # fails when it was the end, and not an empty piece
        except OSError:
            pass

    async def say_end(pipe):
        """An empty piece is the end for who reads it. The next one is for whoever reads on."""
        try:
            for _ in range(ENDS):
                await proactor.send(pipe, b"")
                if not await loop.run_in_executor(threads, flush, pipe.handle):  # waits until somebody has read it
                    return
        except (OSError, ValueError):
            pass

    await asyncio.gather(*(door() for _ in range(READY)))
