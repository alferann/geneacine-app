"""The browser of the searches: a real Chrome, for the sites that need one.

    python -I -m geneacine.browser

This is a service apart: the searches may not open the local sockets that Chrome needs.
It opens Chrome for whoever brings the key of the moment, which is in `navigateur.json`
beside the tree with the port to knock at, and which opens one visit only. Neither the
box nor another user of this machine can read it.

A visit is one connection, one JSON message on each line, and one new box (box.py). As
soon as the connection breaks, even while a page loads, the box is thrown away with all
that ran in it. One visit at a time. A site that refuses the browser ends it too.

Two controls hold what a page asks for: in chrome.py each address before it leaves, the
ones of scripts and redirections too; in relay.py, where it really leads.
"""

import asyncio
import json
import secrets
import sys
from base64 import b64encode
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hmac import compare_digest
from pathlib import Path

from .box import PORT, PROGRAM, NoBox, boxed, missing
from .chrome import SLOWEST, Chrome, Gone, Refused, driving
from .pieces import LARGEST, Bad
from .relay import relaying
from .tree import data_folder, write_file

KEY = "navigateur.json"
# In seconds: to bring the key or wait for the end of another visit, and without being
# asked anything.
PATIENCE, IDLE = 10, 15 * 60
# In bytes, for one message of Chrome, where a file is written in base64.
LONGEST = LARGEST * 3 // 2
OPTIONS = (
    "--headless",
    # It cannot protect itself inside the box: the box does.
    "--no-sandbox",
    "--remote-debugging-pipe",
    "--user-data-dir=/tmp/profile",
    f"--proxy-server=http://127.0.0.1:{PORT}",
    "--proxy-bypass-list=<-loopback>",
    "--no-startup-window",
    "--no-first-run",
    "--disable-gpu",
    # What it does on its own, most of it with Google. relay.py refuses the rest.
    "--disable-background-networking",
    "--disable-breakpad",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-domain-reliability",
    "--disable-extensions",
    "--disable-sync",
    # A page opened before anybody asks for it is still one that the site gives. And one
    # that comes back whole from memory does not say which images it had received.
    "--disable-features=Prerender2,BackForwardCache,IsolateOrigins,site-per-process",
    # The frames of a page in one process: the driver reads them as one page. What this
    # keeps apart is of no use here: a visit has no account, and forgets all.
    "--disable-site-isolation-trials",
    "--window-size=1280,1000",
    "--no-pings",
)


@asynccontextmanager
async def browsing(seen: dict[str, float]) -> AsyncIterator[Chrome]:
    """A new browser, in a new box."""
    with boxed([PROGRAM, *OPTIONS]) as (door, pipe):
        reader, writer = await asyncio.open_unix_connection(sock=pipe, limit=LONGEST)
        try:
            async with driving(reader, writer, seen) as chrome:
                async with relaying(door, chrome.asked):
                    async with asyncio.timeout(SLOWEST):
                        await chrome.start()
                    yield chrome
        finally:
            # The box closes this pipe, and the next visit can be given its number:
            # asyncio would refuse it as long as it holds the old one.
            writer.transport.abort()


# The service


class Service:
    def __init__(self, folder: Path):
        self.file = folder / KEY
        self.key = ""
        self.port = 0
        self.alone = asyncio.Lock()
        # When each site gave its last page: the next visit waits for its time too.
        self.seen: dict[str, float] = {}

    async def run(self) -> None:
        server = await asyncio.start_server(self.answer, "127.0.0.1", 0)
        self.port = server.sockets[0].getsockname()[1]
        self.change_key()
        await server.serve_forever()

    def change_key(self) -> None:
        key = secrets.token_hex(32)
        write_file(self.file, json.dumps({"port": self.port, "key": key}).encode())
        # Only once it is written: on a full disk, the one of the file still opens.
        self.key = key

    async def answer(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            async with asyncio.timeout(PATIENCE):
                brought = await reader.readline()
            # Whoever does not have it is not told anything.
            if compare_digest(brought.strip(), self.key.encode()):
                self.change_key()
                await self._visit(reader, writer)
        except (OSError, ValueError):
            pass
        finally:
            writer.close()

    async def _visit(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """As long as the other end holds the connection, and no longer."""
        lines: asyncio.Queue[bytes] = asyncio.Queue()

        async def hear() -> None:
            while line := await reader.readline():
                lines.put_nowait(line)

        tasks = [
            asyncio.create_task(one) for one in (hear(), self._work(lines, writer))
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _work(
        self, lines: asyncio.Queue[bytes], writer: asyncio.StreamWriter
    ) -> None:
        async def say(said: dict) -> None:
            writer.write(json.dumps(said).encode() + b"\n")
            try:
                async with asyncio.timeout(PATIENCE):
                    await writer.drain()
            except TimeoutError:
                # A client that stopped reading must not hold the only browser.
                writer.transport.abort()
                raise ConnectionError from None

        try:
            async with asyncio.timeout(PATIENCE):
                await self.alone.acquire()
        except TimeoutError:
            await say({"erreur": "une autre visite est en cours"})
            return
        chrome = None
        try:
            async with browsing(self.seen) as chrome:
                await say({"pret": True})
                refused = False
                while not refused:
                    async with asyncio.timeout(IDLE):
                        line = await lines.get()
                    try:
                        found = await chrome.do(json.loads(line))
                    except Bad as error:
                        refused = isinstance(error, Refused)
                        found = {"erreur": str(error), "fini": refused}
                        if refused:
                            found["site"] = error.site
                    if "contenu" in found:
                        found["contenu"] = b64encode(found["contenu"]).decode()
                    await say(found | {"pages": chrome.pages})
        except* (NoBox, Gone, TimeoutError, Bad):
            await say(
                {
                    "erreur": "le navigateur s’est arrêté : la visite est finie",
                    "pages": chrome.pages if chrome else 0,
                }
            )
        finally:
            self.alone.release()


if __name__ == "__main__":
    if reason := missing():
        sys.exit(reason)
    asyncio.run(Service(data_folder()).run())
