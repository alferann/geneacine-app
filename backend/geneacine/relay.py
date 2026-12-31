"""The only way out of the box: to a site that a page asks for, on the public Internet.

The browser asks this relay for each connection, by the name of the site. The relay
finds the address itself and goes to the very one it looked at: a name can answer
another one the next time that it is asked. What then goes through is encrypted from the
browser to the site, and is not read here.

Chrome also calls Google on its own. No page asked for those names: they are refused
like any other, and no list of them has to be kept.
"""

import asyncio
import re
import socket
from collections.abc import AsyncIterator, Container
from contextlib import asynccontextmanager

from .pieces import is_public

# In seconds, to reach a site.
PATIENCE = 30
ASKED = re.compile(rb"CONNECT ([\w.-]{1,253}):443 HTTP/1\.1\r\n")


class Closed(Exception):
    """This does not go out."""


@asynccontextmanager
async def relaying(door: socket.socket, asked: Container[str]) -> AsyncIterator[None]:
    """Answer at this door, for the sites that are in `asked` at that moment."""
    carried: set[asyncio.Task] = set()

    def carry(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(_carry(reader, writer, asked))
        carried.add(task)
        task.add_done_callback(carried.discard)

    server = await asyncio.start_server(carry, sock=door)
    try:
        yield
    finally:
        server.close()
        for task in carried:
            task.cancel()
        await asyncio.gather(*carried, return_exceptions=True)


async def _carry(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, asked: Container[str]
) -> None:
    there = None
    try:
        async with asyncio.timeout(PATIENCE):
            address = await find(_read(await reader.readuntil(b"\r\n\r\n"), asked))
            site, there = await asyncio.open_connection(*address)
        writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
        ways = [_pour(reader, there), _pour(site, writer)]
        tasks = [asyncio.create_task(way) for way in ways]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (Closed, OSError, EOFError, asyncio.LimitOverrunError):
        writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
    finally:
        writer.close()
        if there:
            # Not close(): it would wait for a site that stopped reading.
            there.transport.abort()


def _read(head: bytes, asked: Container[str]) -> str:
    """The site, when it is one of those asked for: neither http nor another port."""
    found = ASKED.match(head)
    site = found[1].decode().lower() if found else ""
    if site not in asked:
        raise Closed
    return site


async def find(site: str) -> tuple[str, int]:
    """Where it is, when all its addresses are public and none is of this machine."""
    # Version 4 alone, as in pieces.py.
    found = await asyncio.get_running_loop().getaddrinfo(
        site, 443, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    there = [address[0] for *_, address in found]
    if not all(is_public(one) and not is_ours(one) for one in there):
        raise Closed
    return there[0], 443


def is_ours(address: str) -> bool:
    """This machine also has a public address, and may not filter its own calls."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
        # Nothing is sent: Linux only says from where it would go.
        way.connect((address, 443))
        return way.getsockname()[0] == address


async def _pour(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while part := await reader.read(2**16):
        writer.write(part)
        await writer.drain()
