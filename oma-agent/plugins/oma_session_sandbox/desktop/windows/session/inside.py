"""The relay of a session, in its container: inside.py

The session's programs reach two ports of it on 127.0.0.1, the broker's and the web proxy's. What they say goes over this
program's input and output to OMA's process (``wire.py``), which alone can connect to those. It also serves ``nothing.py``."""

import asyncio
import os
import socket
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(__file__))

import nothing  # ty: ignore[unresolved-import]  # beside this file
import wire  # ty: ignore[unresolved-import]

DOORS = (b"broker", b"web proxy")


def listen():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    sock.setblocking(False)
    return sock


async def taken(client):
    return client


async def serve():
    loop = asyncio.get_running_loop()
    line, room, number = wire.Wire(sys.stdin.buffer, sys.stdout.buffer, loop, lambda *_: None), asyncio.Semaphore(wire.MOST), 0

    async def door(sock, name):
        nonlocal number
        while True:
            await room.acquire()  # with all in use, the next one waits
            client = (await loop.sock_accept(sock))[0]
            client.setblocking(False)
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            number += 1
            line.send(wire.OPEN, number, name)
            line.connect(number, taken(client)).task.add_done_callback(lambda _: room.release())

    socks = [listen() for _ in DOORS]
    doors = [asyncio.create_task(door(sock, name)) for sock, name in zip(socks, DOORS)]
    line.send(wire.HELLO, 0, " ".join(str(sock.getsockname()[1]) for sock in socks).encode())
    gone = asyncio.create_task(line.lost.wait())
    if nothing.closed():
        doors.append(asyncio.create_task(nothing.serve()))
    await asyncio.wait([gone, *doors], return_when=asyncio.FIRST_COMPLETED)


if __name__ == "__main__":
    asyncio.run(serve())
    os._exit(0)  # a thread still waits for input
