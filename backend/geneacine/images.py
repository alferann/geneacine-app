"""The images of the documents, the only form in which one leaves the server.

Each is drawn once by draw.py, in a process that is stopped when it takes too much, then
kept in `images/` beside the tree. This cache can be deleted at any time: nothing else
is written there, and nothing else is written by a GET.
"""

import asyncio
import errno
import logging
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import suppress
from hashlib import file_digest, sha256
from pathlib import Path

from fastapi.concurrency import run_in_threadpool

from .confine import protections
from .documents import CACHE
from .draw import (
    DISK_FULL,
    SECONDS,
    TOO_LARGE,
    UNPROTECTED,
    UNREADABLE,
    has_pages,
)

log = logging.getLogger(__name__)
DRAWER = Path(__file__).with_name("draw.py")
# Another way of drawing gives other images.
RECIPE = sha256(DRAWER.read_bytes()).digest()
CACHE_SIZE = 500 * 2**20
LARGEST_DOCUMENT = 200 * 2**20
# How many are drawn at once. What the viewer asks for never waits for the thumbnails,
# unless they are of large documents: these come one by one, for the memory they take.
AT_ONCE = {"small": 2, "large": 1, "pages": 1, "roomy": 1}
# A photo sent from the browser. The cache does not keep it: it becomes a document.
SENT = "sent"
# What is asked for by dozens waits with the thumbnails.
LANES = {"small": "small", "face": "small", "pages": "pages"}
# Longer than the time of processor that draw.py gives itself: the disk can be slow.
PATIENCE = SECONDS + 5
# Before another try, when it was not the fault of the document.
REST = 60
REFUSED_KEPT = 10_000
DRAFT = "brouillon-"
# What is ours in the folder: an image under its key, or one being drawn.
OURS = re.compile(rf"[0-9a-f]{{64}}|{DRAFT}\w+")
NUMBER = re.compile(rb"[0-9]{1,9}")
# How a process ends by its own doing: too long, too large an answer, or a crash.
ITS_FAULT = {
    -getattr(signal, f"SIG{name}")
    for name in "XCPU XFSZ SEGV ABRT BUS FPE ILL TRAP SYS".split()
}


class Unreadable(Exception):
    """It is not a document that can be shown, or it takes too much to draw."""


class Unprotected(Exception):
    """This machine has nothing to close the doors of the process that draws with."""


class _Lane:
    """Limits work in one lane; when `latest`, the newest waiter goes next."""

    def __init__(self, most: int, latest: bool = False):
        self.free = most
        self.latest = latest
        self.waiting: deque[asyncio.Future[None]] = deque()

    async def __aenter__(self) -> None:
        if self.free > 0:
            self.free -= 1
            return
        turn: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.waiting.append(turn)
        try:
            await turn
        except BaseException:
            if turn.done() and not turn.cancelled():
                self._release()
            else:
                with suppress(ValueError):
                    self.waiting.remove(turn)
            raise

    async def __aexit__(self, *_: object) -> None:
        self._release()

    def _release(self) -> None:
        while self.waiting:
            turn = self.waiting.pop() if self.latest else self.waiting.popleft()
            if not turn.done():
                turn.set_result(None)
                return
        self.free += 1


class _Work:
    """What a request waits for. Once given up, its process is stopped."""

    def __init__(self) -> None:
        self.given_up = False
        self.process: subprocess.Popen | None = None

    def give_up(self) -> None:
        self.given_up = True
        if self.process:
            self.process.kill()

    def run(self, document: int, to: int, *arguments: str) -> int | None:
        """How the process ended, None when it had to be stopped."""
        self.process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-I", DRAWER, *arguments],
            stdin=document,
            stdout=to,
            stderr=subprocess.DEVNULL,
            # Nothing of ours: what it reads was written by somebody else.
            env={},
            cwd="/",
        )
        # It may have been given up just before there was a process to stop.
        if self.given_up:
            self.process.kill()
        try:
            return self.process.wait(PATIENCE)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            return None


class Images:
    def __init__(self, data: Path):
        self.folder = data / CACHE
        # The thumbnails on the screen now come before those scrolled past.
        self.lanes = {
            name: _Lane(most, name in ("small", "roomy"))
            for name, most in AT_ONCE.items()
        }
        # Not tried again until the file changes or the application starts again.
        self.refused: set[str] = set()
        self.unprotected = False
        # Nor these before that time: the document may be good.
        self.resting: dict[str, float] = {}

    async def draw(
        self,
        file: Path,
        size: str,
        page: int = 1,
        turn: int = 0,
        frame: Sequence[float] = (),
    ) -> bytes:
        """A clean JPEG. FileNotFoundError when there is no such document."""
        return await self._make(file, size, *map(str, (page, turn, *frame)))

    async def rewrite(self, file: Path) -> bytes:
        """The whole of a file that nobody asks for again: it is not cached."""
        return await self._make(file, SENT, "1", "0")

    async def count_pages(self, file: Path) -> int:
        """1 for an image of one page, even damaged: nobody looked inside."""
        if not await run_in_threadpool(_has_pages, file):
            return 1
        return int(await self._make(file, "pages"))

    async def _make(self, file: Path, *how: str) -> bytes:
        made = await run_in_threadpool(self._look, file, how)
        lane = LANES.get(how[0], "large")
        for name, options in ((lane, ()), ("roomy", ("--roomy",))):
            if made is None:
                async with self.lanes[name]:
                    made = await _finish(
                        lambda work, options=options: self._draw(
                            work, file, how, options
                        )
                    )
        return made

    def _look(self, file: Path, how: tuple[str, ...]) -> bytes | None:
        document = open_original(file)
        try:
            return self._read(_key(file, document, *how))
        finally:
            os.close(document)

    def _draw(
        self, work: _Work, file: Path, how: tuple[str, ...], options: tuple[str, ...]
    ) -> bytes | None:
        """None when it needs more room.

        The document is opened only now: many can wait, few files can be open.
        """
        if work.given_up:
            return None
        document = open_original(file)
        try:
            key = _key(file, document, *how)
            # Somebody else may have asked for the same one meanwhile.
            return self._read(key) or self._run(work, document, key, options, how)
        finally:
            os.close(document)

    def _run(
        self,
        work: _Work,
        document: int,
        key: str,
        options: tuple[str, ...],
        how: tuple[str, ...],
    ) -> bytes | None:
        self.folder.mkdir(mode=0o700, exist_ok=True)
        self.folder.chmod(0o700)
        # Readable by its owner only.
        handle, draft = tempfile.mkstemp(prefix=DRAFT, dir=self.folder)
        try:
            code = work.run(document, handle, *options, *how)
            if code == 0:
                # The process may have been taken over: only a number is a number.
                if how[0] == "pages" and not NUMBER.fullmatch(os.pread(handle, 11, 0)):
                    code = UNREADABLE
            if code == 0:
                kept = None if how[0] == SENT else self.folder / key
                return self._keep(handle, draft, kept)
            if code == TOO_LARGE and not options:
                return None
            self._refuse(key, code, work)
        finally:
            os.close(handle)
            with suppress(FileNotFoundError):
                os.unlink(draft)

    def _refuse(self, key: str, code: int | None, work: _Work) -> None:
        """Only what the document did is held against it."""
        if code == UNPROTECTED and not protections():
            # It will not change before the machine starts again.
            self.unprotected = True
            raise Unprotected
        if code == DISK_FULL:
            raise OSError(errno.ENOSPC, "no room left for the images")
        # Said by a machine that has a protection, it comes from a trapped document.
        its_fault = code in (UNREADABLE, UNPROTECTED) or code in ITS_FAULT
        if code != UNREADABLE and not work.given_up:
            log.warning("A document could not be drawn: %s", code or "too long")
        for kept in (self.refused, self.resting):
            if len(kept) >= REFUSED_KEPT:
                kept.clear()
        if its_fault:
            self.refused.add(key)
            raise Unreadable
        if not work.given_up:
            self.resting[key] = time.monotonic() + REST
        raise OSError(errno.EAGAIN, "to be tried again later")

    def _read(self, key: str) -> bytes | None:
        if self.unprotected:
            raise Unprotected
        if key in self.refused:
            raise Unreadable
        if time.monotonic() < self.resting.get(key, 0):
            raise OSError(errno.EAGAIN, "to be tried again later")
        kept = self.folder / key
        try:
            made = kept.read_bytes()
            # The ones that nobody looks at are the first to go.
            os.utime(kept)
        except FileNotFoundError:
            return None
        return made

    def _keep(self, handle: int, draft: str, kept: Path | None) -> bytes:
        with open(handle, "rb", closefd=False) as file:
            file.seek(0)
            made = file.read()
        if kept is None:
            return made
        # The cache may be deleted at this very moment.
        with suppress(FileNotFoundError):
            Path(draft).replace(kept)
            self._make_room()
        return made

    def _make_room(self) -> None:
        """Delete the images not looked at for the longest time, when all is full."""
        found = []
        with os.scandir(self.folder) as entries:
            for entry in entries:
                # Nothing that somebody else would have put there.
                if not OURS.fullmatch(entry.name):
                    continue
                with suppress(FileNotFoundError):
                    said = entry.stat(follow_symlinks=False)
                    found.append((said.st_mtime_ns, said.st_size, entry.path))
        room = CACHE_SIZE - sum(size for _, size, _ in found)
        for _, size, path in sorted(found):
            if room >= 0:
                break
            Path(path).unlink(missing_ok=True)
            room += size


async def _finish(do: Callable[[_Work], bytes | None]) -> bytes | None:
    """Do it in a thread. Given up, it is over before anything else begins."""
    work = _Work()
    doing = asyncio.ensure_future(run_in_threadpool(do, work))
    try:
        return await asyncio.shield(doing)
    except asyncio.CancelledError:
        work.give_up()
        await asyncio.wait([doing])
        # Nobody is there to hear how it ended.
        doing.exception()
        raise


def open_original(file: Path, most: float | None = None) -> int:
    """The original, to read only. Neither a link nor something that never ends.

    `file` has no link left in it. One that took the place of a folder since then would
    lead elsewhere: what was opened must be there, and not only be called that.
    """
    document = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    said = os.fstat(document)
    if os.readlink(f"/proc/self/fd/{document}") != str(file):
        os.close(document)
        raise FileNotFoundError(errno.ENOENT, "it is no longer there")
    if stat.S_ISREG(said.st_mode) and said.st_size <= (most or LARGEST_DOCUMENT):
        return document
    os.close(document)
    raise Unreadable


def file_version(file: Path | None) -> str | None:
    """When the digest and page count in 'opened' can be reused. A replacement
    can preserve both size and modification time, but changes the inode or ctime."""
    try:
        said = file and file.stat()
    except OSError:
        return None
    return (
        said and f"{said.st_ino} {said.st_size} {said.st_mtime_ns} {said.st_ctime_ns}"
    )


def read_digest(file: Path) -> str:
    """What tells it from any other: its name can stay when its content changes."""
    with open(open_original(file), "rb") as document:
        return file_digest(document, "sha256").hexdigest()


def _has_pages(file: Path) -> bool:
    with open(open_original(file), "rb") as document:
        return has_pages(document)


def _key(file: Path, document: int, *arguments: str) -> str:
    """Its name in the cache: another one as soon as the original changes."""
    said = os.fstat(document)
    version = said.st_ino, said.st_size, said.st_mtime_ns, said.st_ctime_ns
    return sha256(repr((RECIPE, str(file), version, arguments)).encode()).hexdigest()
