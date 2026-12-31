"""The box of the browser: what a program that took the browser over finds inside.

Python runs there in the place of Chrome, and does its worst."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from build_family import MEDIA

from geneacine import box
from geneacine.agents import _processes

pytestmark = pytest.mark.skipif(bool(box.missing()), reason=str(box.missing()))

TOOLS = """
import ctypes, errno, json, os, socket, sys, time
from pathlib import Path
libc = ctypes.CDLL(None, use_errno=True)

def say(said):
    os.write(4, json.dumps(said).encode())

def attempt(do, *given):
    try:
        do(*given)
    except OSError as error:
        return errno.errorcode[error.errno]
    return "open"

def call(number, *given):
    ctypes.set_errno(0)
    done = libc.syscall(number, *map(ctypes.c_long, (*given, 0, 0, 0, 0, 0)[:5]))
    return errno.errorcode[ctypes.get_errno()] if done == -1 else "open"

"""


def python(code):
    return [*box._python(), "-c", TOOLS + code]


def inside(code):
    """What this code says, in a box."""
    with box.boxed(python(code)) as (_, pipe):
        return json.loads(b"".join(iter(lambda: pipe.recv(2**16), b"")))


def test_the_door_is_answered_from_outside():
    code = f"""
with socket.create_connection(("127.0.0.1", {box.PORT})) as way:
    say(way.recv(9).decode())
"""
    with box.boxed(python(code)) as (door, pipe):
        with door.accept()[0] as way:
            way.sendall(b"public")
        assert json.loads(pipe.recv(99)) == "public"


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.1",
        "100.100.100.100",  # the private network
        "172.17.0.1",  # Docker
        "169.254.169.254",  # what a host tells its virtual machines
        "192.0.2.1",  # anybody
    ],
)
def test_no_network_is_there(address):
    code = f"say(attempt(socket.create_connection, ({address!r}, 443), 2))"
    assert inside(code) == "ENETUNREACH"


def test_this_machine_is_not_there():
    with socket.create_server(("127.0.0.1", 0)) as ours:
        code = f"say(attempt(socket.create_connection, {ours.getsockname()}, 2))"
        assert inside(code) == "ECONNREFUSED"


def test_the_local_sockets_are_not_there(tmp_path):
    """The one of Docker gives the whole machine."""
    named, nameless = str(tmp_path / "docker.sock"), f"\0geneacine-{os.getpid()}"
    with socket.socket(socket.AF_UNIX) as one, socket.socket(socket.AF_UNIX) as other:
        for way, name in ((one, named), (other, nameless)):
            way.bind(name)
            way.listen()
        code = f"""
say([attempt(socket.socket(socket.AF_UNIX).connect, one)
     for one in ({named!r}, {nameless!r}, "/run/docker.sock", "/var/run/docker.sock")])
"""
        assert inside(code) == ["ENOENT", "ECONNREFUSED", "ENOENT", "ENOENT"]


def test_neither_the_tree_nor_the_keys_are_there(data, home):
    data.mkdir()
    for file in (data / "arbre.sqlite", home / ".credentials.json"):
        file.write_text("secret")
    hidden = [*map(str, (data, home, MEDIA, Path(__file__))), "/home", "/run", "/var"]
    said = inside(
        f"say([[os.path.exists(one) for one in {hidden}],"
        " *(sorted(os.listdir(one)) for one in ('/', '/etc', '/usr', '/tmp'))])"
    )
    there = "chrome dev etc lib lib64 proc python tmp usr"
    assert said == [
        [False] * len(hidden),
        there.split(),
        ["fonts"],
        ["lib", "lib64", "share"],
        [],
    ]


def test_what_started_it_is_not_told(monkeypatch):
    monkeypatch.setenv("GENEACINE_SECRET", "do-not-tell")
    said = inside("""
files = [one / "environ" for one in Path("/proc").iterdir() if one.name.isdigit()]
say([len(files), "".join(one.read_text() for one in files), socket.gethostname()])
""")
    assert said[0] == 2
    assert "GENEACINE" not in said[1] and "/home" not in said[1]
    assert said[2] == "box"


def test_nothing_of_the_machine_is_written():
    said = inside("""
places = "/ /chrome /python /etc/fonts /usr/lib /usr/share /tmp /dev/shm".split()
say([attempt(open, one + "/new", "w") for one in places])
""")
    assert said == ["EROFS"] * 6 + ["open"] * 2


def test_what_is_written_is_bounded():
    said = inside(f"""
with open("/tmp/new", "wb") as file:
    say(attempt(os.posix_fallocate, file.fileno(), 0, {box.ROOM} + 1))
""")
    assert said == "ENOSPC"


def test_the_calls_that_a_browser_has_no_use_for_are_refused():
    said = inside(f"say([call(one) for one in {[*box.REFUSED.values()]}])")
    refused = dict(zip(box.REFUSED, said, strict=True))
    assert refused == dict.fromkeys(box.REFUSED, "EPERM")


def test_another_box_or_an_unknown_call_is_refused():
    new_user, new_network, child = 0x10000000, 0x40000000, signal.SIGCHLD
    said = inside(f"""
kinds = (socket.AF_NETLINK, socket.AF_PACKET, socket.AF_VSOCK, socket.AF_ALG)
say([
    call({box.CLONE}, {new_user} | {child}), call({box.CLONE}, {new_network}),
    call({box.CLONE3}), call({box.LAST} + 1), call(0x40000000 + 39),
    *(attempt(socket.socket, one, socket.SOCK_DGRAM) for one in kinds),
])
""")
    assert said == ["EPERM"] * 2 + ["ENOSYS"] * 3 + ["EPERM"] * 4


STUBBORN = """
import signal
for one in range(3):
    if not os.fork():
        os.setsid()
        break
signal.signal(signal.SIGTERM, signal.SIG_IGN)
say("x")
time.sleep(60)
"""


def descend(parent):
    """What descends from this process and still runs."""
    children, found, left = {}, set(), [parent]
    for pid, above, state in _processes():
        if state != "Z":
            children.setdefault(above, []).append(pid)
    while left:
        new = children.get(left.pop(), [])
        found.update(new)
        left += new
    return found


def runs(pid):
    return any(pid == one and state != "Z" for one, _, state in _processes())


def test_nothing_is_left_at_the_end():
    before = descend(os.getpid())
    with box.boxed(python(STUBBORN)) as (_, pipe):
        said = b""
        while said.count(b"x") < 4:
            said += pipe.recv(99)
        there = descend(os.getpid()) - before
        assert len(there) >= 5
    assert not [one for one in there if runs(one)]


def test_nothing_is_left_when_what_opened_it_is_killed():
    code = (
        "import sys, time\nfrom geneacine import box\n"
        "with box.boxed(sys.argv[1:]) as (_, pipe):\n"
        "    print(pipe.recv(1), flush=True)\n    time.sleep(60)"
    )
    command = [sys.executable, "-I", "-c", code, *python(STUBBORN)]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as opened:  # noqa: S603
        try:
            opened.stdout.readline()
            there = descend(opened.pid)
            assert len(there) >= 3
        finally:
            opened.kill()
    until = time.monotonic() + 5
    while left := [one for one in there if runs(one)]:
        assert time.monotonic() < until, left
        time.sleep(0.02)


def test_without_a_box_nothing_runs(monkeypatch):
    monkeypatch.setattr(box.shutil, "which", lambda name: "/bin/false")
    with pytest.raises(box.NoBox), box.boxed(python("say('here')")):
        pass
    monkeypatch.setattr(box.shutil, "which", lambda name: None)
    assert "bubblewrap" in box.missing()
    with pytest.raises(box.NoBox), box.boxed(python("say('here')")):
        pass
