"""Closes the doors behind the process that draws a document.

A trapped image or PDF can make a decoder run anything. Two protections of Linux, that
need neither root nor a dependency, then leave it nothing to reach:

- Landlock: the only files it can open are those of Python and the fonts, to read;
- seccomp: it can only call what drawing needs. No file is written, no network, no
  signal, no other process, whatever the version of Landlock.

What was opened before stays open: here, the document to read and the image to write.
The name of the document can still be found, and existing files told from missing ones
by whoever guesses their name.

With only one of the two protections, documents are drawn and the application says at
its start what is left open. With none, nothing is drawn.
"""

import ctypes
import errno
import os
import platform
import struct
import sys
from functools import cache

FONTS = ("/usr/share/fonts", "/usr/share/X11/fonts", "/usr/local/share/fonts")

# The numbers of <asm/unistd.h>, for x86_64 then for aarch64.
MACHINES = {"x86_64": 0xC000003E, "aarch64": 0xC00000B7}
OPENAT = (257, 56)
ALLOWED = {
    # The document, the image, the fonts, what Python imports late.
    "read": (0, 63),
    "pread64": (17, 67),
    "readv": (19, 65),
    "write": (1, 64),
    "writev": (20, 66),
    "lseek": (8, 62),
    "close": (3, 57),
    "getdents64": (217, 61),
    "fstat": (5, 80),
    "newfstatat": (262, 79),
    "statx": (332, 291),
    "stat": (4, None),
    "lstat": (6, None),
    "readlink": (89, None),
    "readlinkat": (267, 78),
    "getcwd": (79, 17),
    # Memory.
    "mmap": (9, 222),
    "munmap": (11, 215),
    "mremap": (25, 216),
    "mprotect": (10, 226),
    "madvise": (28, 233),
    "brk": (12, 214),
    # Itself.
    "futex": (202, 98),
    "getpid": (39, 172),
    "gettid": (186, 178),
    "getrandom": (318, 278),
    "clock_gettime": (228, 113),
    "sched_yield": (24, 124),
    "sched_getaffinity": (204, 123),
    "sysinfo": (99, 179),
    "uname": (63, 160),
    "rt_sigaction": (13, 134),
    "rt_sigprocmask": (14, 135),
    "rt_sigreturn": (15, 139),
    "sigaltstack": (131, 132),
    "exit": (60, 93),
    "exit_group": (231, 94),
}

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
# How many rights each version of Landlock knows; the next ones know at least the last.
RIGHTS = {1: 13, 2: 14, 3: 15, 4: 15}
READ_FILE, READ_DIR = 1 << 2, 1 << 3
BIND_TCP, CONNECT_TCP = 1 << 0, 1 << 1
SET_SECCOMP, SET_NO_NEW_PRIVS = 22, 38

# A filter of seccomp is a small program: these are its instructions.
LOAD, EQUAL, ANY_BIT, RETURN = 0x20, 0x15, 0x45, 0x06
ALLOW, REFUSE, KILL = 0x7FFF0000, 0x00050000 | errno.EPERM, 0x80000000
CALL, MACHINE, THIRD_ARGUMENT = 0, 4, 32

libc = ctypes.CDLL(None, use_errno=True)


class Unprotected(Exception):
    """Neither protection exists here."""


def confine() -> list[str]:
    """For the rest of this process. The protections that this machine has.

    OSError when one that it has fails: it is not the time to go on without it.
    """
    _called(libc.prctl(SET_NO_NEW_PRIVS, *map(ctypes.c_ulong, (1, 0, 0, 0))))
    closed = []
    if version := landlock_version():
        _close_files(version)
        closed.append("landlock")
    if platform.machine() in MACHINES and _close_calls(platform.machine()):
        closed.append("seccomp")
    if not closed:
        raise Unprotected
    return closed


def missing() -> str | None:
    """What this machine lets a trapped document do, None when all is closed."""
    closed = protections()
    if not closed:
        return "neither Landlock nor seccomp works here: no document is drawn"
    if "seccomp" not in closed:
        return (
            "seccomp does not work here: a trapped document could use the network, stop"
            " the application, and change the dates and permissions of files"
        )
    if "landlock" not in closed:
        return (
            "this kernel has no Landlock: a trapped document could read files, but send"
            " them nowhere"
        )
    return None


@cache
def protections() -> list[str]:
    """Tried for good, in a process of its own: some machines only refuse then."""
    # Not above: the process that draws has no use for it.
    import subprocess

    tried = subprocess.run(  # noqa: S603
        [sys.executable, "-I", __file__], capture_output=True, text=True, cwd="/"
    )
    return tried.stdout.split()


def landlock_version() -> int:
    """0 without Landlock: too old a kernel, or one started without it."""
    return max(0, _call(CREATE_RULESET, None, 0, 1))


def _close_files(version: int) -> None:
    rights = (1 << RIGHTS.get(version, 15)) - 1
    said = struct.pack("Q", rights)
    if version >= 4:
        said += struct.pack("Q", BIND_TCP | CONNECT_TCP)
    rules = _called(_call(CREATE_RULESET, said, len(said), 0))
    for folder in {sys.prefix, sys.base_prefix, *FONTS}:
        try:
            place = os.open(folder, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            continue
        rule = struct.pack("=Qi", READ_FILE | READ_DIR, place)
        _called(_call(ADD_RULE, rules, 1, rule, 0))
        os.close(place)
    _called(_call(RESTRICT_SELF, rules, 0))
    os.close(rules)


def _close_calls(machine: str) -> bool:
    """False when the kernel does not have it, or refuses it."""
    lines = _filter(machine)
    code = b"".join(struct.pack("HBBI", *line) for line in lines)
    kept = ctypes.create_string_buffer(code, len(code))
    program = struct.pack("HP", len(lines), ctypes.addressof(kept))
    if libc.prctl(SET_SECCOMP, ctypes.c_ulong(2), program, 0, 0) == 0:
        return True
    if ctypes.get_errno() in (errno.EINVAL, errno.ENOSYS, errno.EPERM, errno.EACCES):
        return False
    raise OSError(ctypes.get_errno(), "seccomp could not be set")


def _filter(machine: str) -> list[tuple[int, int, int, int]]:
    """An instruction, how many to skip if it is true, or if it is false, a value."""
    place = [*MACHINES].index(machine)
    known = [call[place] for call in ALLOWED.values() if call[place] is not None]
    to_write = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC
    return [
        (LOAD, 0, 0, MACHINE),
        (EQUAL, 1, 0, MACHINES[machine]),
        (RETURN, 0, 0, KILL),
        (LOAD, 0, 0, CALL),
        (EQUAL, 0, 3, OPENAT[place]),
        (LOAD, 0, 0, THIRD_ARGUMENT),
        (ANY_BIT, len(known) + 1, 0, to_write),
        (RETURN, 0, 0, ALLOW),
        *((EQUAL, len(known) - at, 0, call) for at, call in enumerate(known)),
        (RETURN, 0, 0, REFUSE),
        (RETURN, 0, 0, ALLOW),
    ]


def _call(number: int, *arguments: int | bytes | None) -> int:
    # Those that are not said would otherwise be whatever is in the registers.
    given = [ctypes.c_long(a) if isinstance(a, int) else a for a in arguments]
    return libc.syscall(ctypes.c_long(number), *given)


def _called(result: int) -> int:
    if result < 0:
        raise OSError(ctypes.get_errno(), "a protection could not be set")
    return result


if __name__ == "__main__":
    try:
        print(*confine(), flush=True)
    except (Unprotected, OSError):
        print(flush=True)
    os._exit(0)
