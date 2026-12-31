"""The box where the browser of a visit runs: closed on this machine, and thrown away.

A trapped page can take the browser over, and the protection that Chrome gives itself
does not work here. `bwrap` (bubblewrap) is what holds it, needing no root:

- the only files are those of Chrome, of Python, of the libraries and of the fonts, to
  read; what is written stays in memory and goes with the box;
- its network is its own, and empty: neither this machine, nor Docker, nor the private
  network is on it. The only way out is a door that whoever opened the box holds from
  outside: relay.py answers there;
- the calls to Linux that a browser has no use for, and that widen what can be attacked,
  are refused by seccomp.

What the browser says of itself and of its pages comes from inside the box: it is never
trusted here.
"""

import json
import os
import platform
import shutil
import signal
import socket
import struct
import subprocess
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path

from .confine import (
    ALLOW,
    ANY_BIT,
    CALL,
    EQUAL,
    KILL,
    LOAD,
    MACHINE,
    MACHINES,
    REFUSE,
    RETURN,
)

CHROME = Path("/opt/google/chrome")
# Where it is inside. Under its own path, AppArmor would hold it as the Chrome of the
# user, and refuse it the door.
PROGRAM = "/chrome/chrome"
# The door, inside.
PORT = 8080
# In seconds, to close itself in: this machine is shared, and can be slow.
SLOWEST = 20
# In bytes, for all that a visit writes.
ROOM = 256 * 2**20
# The numbers of <asm/unistd_64.h>: Google makes this Chrome for x86_64.
REFUSED = {
    # Looking into other programs.
    "ptrace": 101,
    "process_vm_readv": 310,
    "process_vm_writev": 311,
    "kcmp": 312,
    "pidfd_getfd": 438,
    "perf_event_open": 298,
    # Another box inside this one, where it would be root.
    "unshare": 272,
    "setns": 308,
    "mount": 165,
    "umount2": 166,
    "pivot_root": 155,
    "chroot": 161,
    "open_tree": 428,
    "move_mount": 429,
    "fsopen": 430,
    "fsconfig": 431,
    "fsmount": 432,
    "fspick": 433,
    "mount_setattr": 442,
    # Parts of Linux where most of its holes were found.
    "bpf": 321,
    "io_uring_setup": 425,
    "io_uring_enter": 426,
    "io_uring_register": 427,
    "userfaultfd": 323,
    "add_key": 248,
    "request_key": 249,
    "keyctl": 250,
    "modify_ldt": 154,
    "personality": 135,
    "vmsplice": 278,
    "name_to_handle_at": 303,
    "open_by_handle_at": 304,
    # The machine itself: refused without root already.
    "syslog": 103,
    "acct": 163,
    "swapon": 167,
    "swapoff": 168,
    "reboot": 169,
    "iopl": 172,
    "ioperm": 173,
    "init_module": 175,
    "delete_module": 176,
    "quotactl": 179,
    "kexec_load": 246,
    "finit_module": 313,
    "kexec_file_load": 320,
}
CLONE, CLONE3, SOCKET = 56, 435, 41
# The last one that was looked at here, `futex_requeue`: what comes next is unknown.
LAST = 456
NEW_SPACES = 0x7E020000
FAMILIES = (socket.AF_UNIX, socket.AF_INET, socket.AF_INET6)
GREATER, FIRST_ARGUMENT = 0x25, 16
# As if Linux did not have it: programs then do it in the older way.
ABSENT = 0x00050000 | 38
# What starts the browser. It opens the door from inside, where the network is, and
# gives it outside. Chrome then speaks on 3 and 4, and on nothing else.
START = """
import os, socket, sys
door = socket.create_server(("127.0.0.1", int(sys.argv[1])), backlog=128)
with socket.socket(fileno=0) as outside:
    socket.send_fds(outside, [b"."], [door.fileno()])
    os.dup2(0, 3)
    os.dup2(0, 4)
nothing = os.open("/dev/null", os.O_RDWR)
for one in range(3):
    os.dup2(nothing, one)
os.execv(sys.argv[2], sys.argv[2:])
"""


class NoBox(Exception):
    """The box could not be closed: nothing runs."""


def missing() -> str | None:
    """Why there is no browser here, as the user reads it. None when there is one."""
    if platform.machine() != "x86_64":
        return "Google Chrome n’existe que pour les machines x86_64"
    if not shutil.which("bwrap"):
        return "il manque bwrap (paquet bubblewrap)"
    if not (CHROME / "chrome").exists():
        return f"il manque Google Chrome, dans {CHROME}"
    return None


@contextmanager
def boxed(command: Sequence[str]) -> Iterator[tuple[socket.socket, socket.socket]]:
    """Run this in a new box. Its door, to answer as a server, and what speaks to the
    program. At the end, nothing that ran inside is left.

    In the main thread: were this process killed, the box would go with its thread.
    """
    ours, theirs = socket.socketpair()
    told, tells = os.pipe()
    calls = os.memfd_create("calls")
    os.write(calls, _filter())
    os.lseek(calls, 0, os.SEEK_SET)
    try:
        process = subprocess.Popen(  # noqa: S603
            [*_close(calls, tells), *_python(), "-c", START, str(PORT), *command],
            stdin=theirs,
            stdout=subprocess.DEVNULL,
            pass_fds=(calls, tells),
            # What it was started with can be read inside.
            env={},
        )
    except OSError as error:
        ours.close()
        os.close(told)
        raise NoBox(str(error)) from None
    finally:
        theirs.close()
        os.close(tells)
        os.close(calls)
    first = door = None
    try:
        with open(told) as said:
            first = _hold(said.read())
        ours.settimeout(SLOWEST)
        try:
            _, given, *_ = socket.recv_fds(ours, 1, 1)
        except OSError:
            given = []
        if not given:
            raise NoBox("bwrap did not start")
        door = socket.socket(fileno=given[0])
        yield door, ours
    finally:
        # Linux stops all the others with the first one, and bwrap ends after it.
        if first is None:
            process.kill()
        else:
            # It may be over already.
            with suppress(ProcessLookupError):
                signal.pidfd_send_signal(first, signal.SIGKILL)
            os.close(first)
        process.wait()
        ours.close()
        if door:
            door.close()


def _hold(said: str) -> int:
    """The first process of the box, held by more than its number."""
    try:
        return os.pidfd_open(json.loads(said)["child-pid"])
    except (ValueError, OSError):
        raise NoBox("bwrap did not start") from None


def _python() -> list[str]:
    program = Path(sys.executable).resolve()
    inside = program.relative_to(Path(sys.base_prefix).resolve())
    return [f"/python/{inside}", "-I"]


def _close(calls: int, tells: int) -> list[str]:
    seen = {"/usr/lib": "/usr/lib", "/usr/lib64": "/usr/lib64"}
    seen |= {"/usr/share": "/usr/share", "/etc/fonts": "/etc/fonts"}
    seen |= {str(CHROME): "/chrome", str(Path(sys.base_prefix).resolve()): "/python"}
    program = shutil.which("bwrap")
    if program is None:
        raise NoBox("bwrap is not installed")
    return [
        *(program, "--unshare-all", "--hostname", "box"),
        *("--die-with-parent", "--new-session", "--clearenv"),
        *("--seccomp", str(calls), "--info-fd", str(tells)),
        *(part for one in seen.items() for part in ("--ro-bind-try", *one)),
        *("--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64"),
        *("--proc", "/proc", "--dev", "/dev"),
        *("--size", str(ROOM), "--tmpfs", "/dev/shm"),  # noqa: S108
        *("--size", str(ROOM), "--tmpfs", "/tmp"),  # noqa: S108
        *("--remount-ro", "/", "--chdir", "/tmp"),  # noqa: S108
        *("--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8"),  # noqa: S108
        "--",
    ]


def _filter() -> bytes:
    lines = [
        (LOAD, 0, 0, MACHINE),
        (EQUAL, 1, 0, MACHINES["x86_64"]),
        (RETURN, 0, 0, KILL),
        (LOAD, 0, 0, CALL),
        (GREATER, 0, 1, LAST),
        (RETURN, 0, 0, ABSENT),
        (EQUAL, 0, 1, CLONE3),
        (RETURN, 0, 0, ABSENT),
    ]
    for call in REFUSED.values():
        lines += [(EQUAL, 0, 1, call), (RETURN, 0, 0, REFUSE)]
    lines += [
        (EQUAL, 0, 4, CLONE),
        (LOAD, 0, 0, FIRST_ARGUMENT),
        (ANY_BIT, 0, 1, NEW_SPACES),
        (RETURN, 0, 0, REFUSE),
        (RETURN, 0, 0, ALLOW),
        (EQUAL, 1, 0, SOCKET),
        (RETURN, 0, 0, ALLOW),
        (LOAD, 0, 0, FIRST_ARGUMENT),
        *((EQUAL, len(FAMILIES) - at, 0, one) for at, one in enumerate(FAMILIES)),
        (RETURN, 0, 0, REFUSE),
        (RETURN, 0, 0, ALLOW),
    ]
    return b"".join(struct.pack("HBBI", *line) for line in lines)
