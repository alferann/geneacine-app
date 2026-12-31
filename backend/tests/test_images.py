"""What a document becomes before it leaves the server, and what a trapped one does."""

import asyncio
import os
import socket
import struct
import subprocess
import sys
import time
import zlib
from io import BytesIO

import pytest
from build_family import FAMILY, MEDIA
from PIL import Image, PngImagePlugin

from geneacine import confine, images
from geneacine.app import create_app
from geneacine.draw import DISK_FULL, TOO_LARGE
from geneacine.images import DRAWER, Images, Unreadable
from geneacine.importing import import_gramps

PLACE = b"Valbrume, chez nous"
GROUP = MEDIA / "photos" / "famille.jpg"


@pytest.fixture
def cache(data):
    data.mkdir()
    return Images(data)


@pytest.fixture
def drawer(tmp_path, monkeypatch):
    """Another program in the place of draw.py."""

    def replace(code: str) -> None:
        script = tmp_path / "drawer.py"
        script.write_text(code)
        monkeypatch.setattr(images, "DRAWER", script)

    return replace


def drawn(cache, file, size="small", **how) -> Image.Image:
    made = Image.open(BytesIO(asyncio.run(cache.draw(file, size, **how))))
    made.load()
    assert made.format == "JPEG"
    return made


def halves(size=(80, 40), mode="RGB"):
    """Red on the left, blue on the right."""
    image = Image.new(mode, size, "blue")
    image.paste("red", (0, 0, size[0] // 2, size[1]))
    return image


def reddest(image: Image.Image) -> str:
    """The side where the red half is."""
    width, height = image.size
    sides = {
        "left": (2, height // 2),
        "right": (width - 3, height // 2),
        "top": (width // 2, 2),
        "bottom": (width // 2, height - 3),
    }

    def red(side):
        r, _, b = image.convert("RGB").getpixel(sides[side])
        return r - b

    return max(sides, key=red)


def test_nothing_of_the_original_follows_but_what_one_sees(cache, tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # held upright, the camera turned
    exif[0x010E] = PLACE.decode()
    exif.get_ifd(0x8825)[2] = (45.0, 42.0, 36.0)
    file = tmp_path / "a.jpg"
    halves().save(file, exif=exif, comment=PLACE, xmp=b"<x>" + PLACE, icc_profile=PLACE)
    before = file.read_bytes()
    made = asyncio.run(cache.draw(file, "full"))
    assert before.count(PLACE) == 4 and PLACE not in made
    assert b"Exif" not in made and b"http" not in made
    shown = Image.open(BytesIO(made))
    assert (shown.size, reddest(shown)) == ((40, 80), "top")
    assert file.read_bytes() == before


def test_the_user_turns_it_clockwise(cache, tmp_path):
    file = tmp_path / "a.png"
    halves().save(file)
    sides = [reddest(drawn(cache, file, turn=turn)) for turn in (0, 90, 180, 270)]
    assert sides == ["left", "top", "right", "bottom"]


def test_an_image_is_no_larger_than_what_was_asked(cache, tmp_path):
    file = tmp_path / "a.jpg"
    Image.new("L", (3000, 1500)).save(file)
    sizes = {
        size: drawn(cache, file, size).size for size in ("small", "screen", "full")
    }
    assert sizes == {"small": (512, 256), "screen": (2000, 1000), "full": (3000, 1500)}


def test_a_part_is_as_fine_as_the_original_allows(cache, tmp_path):
    file = tmp_path / "a.png"
    halves((4000, 1000)).save(file)

    def part(*frame, **how):
        return drawn(cache, file, "part", frame=frame, **how)

    # Nothing of what is around it, and its own pixels.
    left = part(0, 0, 50, 100)
    assert left.size == (2000, 1000) and {reddest(left)} <= {"left", "top"}
    assert min(left.getpixel((1997, 500))) < 10 < left.getpixel((1997, 500))[0]
    assert part(25, 0, 75, 40).size == (2000, 400)
    turned = part(25, 0, 75, 40, turn=90)
    assert (turned.size, reddest(turned)) == ((400, 2000), "top")
    assert part(0, 0, 100, 100).size == (2000, 500)


def test_every_kind_of_pixel(cache, tmp_path):
    file = tmp_path / "a.png"
    # What is transparent is on white paper, not on black.
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(file)
    assert drawn(cache, file).getpixel((5, 5)) == (255, 255, 255)
    Image.new("I;16", (20, 20), 32768).save(file)
    assert abs(drawn(cache, file).getpixel((5, 5)) - 128) < 3
    halves(mode="RGB").quantize(4).save(file)
    assert reddest(drawn(cache, file)) == "left"
    Image.new("1", (20, 20), 1).save(file)
    assert drawn(cache, file).getpixel((5, 5)) == 255
    for name in ("a.tif", "a.webp", "a.gif", "cmyk.jpg"):
        mode = "CMYK" if name == "cmyk.jpg" else "RGB"
        halves().convert(mode).save(tmp_path / name)
        assert reddest(drawn(cache, tmp_path / name)) == "left"


def test_the_pages_of_a_pdf(cache):
    file = MEDIA / "actes" / "livret.pdf"
    assert asyncio.run(cache.count_pages(file)) == 2
    assert max(drawn(cache, file, page=2).size) == 512
    assert max(drawn(cache, file, "full").size) == 4000
    with pytest.raises(Unreadable):
        drawn(cache, file, page=3)
    assert asyncio.run(cache.count_pages(MEDIA / "actes" / "registre.png")) == 1


def png_header(width, height):
    """A few bytes that claim to be an immense image."""

    def chunk(kind, content):
        end = struct.pack(">I", zlib.crc32(kind + content))
        return struct.pack(">I", len(content)) + kind + content + end

    said = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = chunk(b"IDAT", zlib.compress(bytes(1000)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", said) + rows + chunk(b"IEND", b"")


TRAPS = {
    "bomb.png": png_header(60_000, 60_000),
    "ribbon.png": png_header(200_000_000, 1),
    "drawing.svg": b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>',
    "page.jpg": b"<!doctype html><script>alert(1)</script>",
    "cut.jpg": (GROUP).read_bytes()[:9000],
    "broken.pdf": b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 1 0 R >>",
    "empty.jpg": b"",
}


@pytest.mark.parametrize("name", TRAPS)
def test_what_cannot_be_shown_is_refused_once_for_all(
    cache, tmp_path, monkeypatch, name
):
    file = tmp_path / name
    file.write_bytes(TRAPS[name])
    with pytest.raises(Unreadable):
        drawn(cache, file)
    assert list(cache.folder.iterdir()) == []
    # The next time costs nothing.
    monkeypatch.setattr(Images, "_run", None)
    with pytest.raises(Unreadable):
        drawn(cache, file)


def test_only_a_regular_file_of_a_reasonable_size_is_opened(
    cache, tmp_path, monkeypatch
):
    os.mkfifo(tmp_path / "endless")
    with pytest.raises(Unreadable):
        drawn(cache, tmp_path / "endless")
    (tmp_path / "link.jpg").symlink_to(GROUP)
    with pytest.raises(OSError):
        drawn(cache, tmp_path / "link.jpg")
    monkeypatch.setattr(images, "LARGEST_DOCUMENT", 1000)
    with pytest.raises(Unreadable):
        drawn(cache, GROUP)


def test_another_original_gives_another_image(cache, tmp_path):
    file = tmp_path / "a.png"
    halves().save(file)
    assert reddest(drawn(cache, file)) == "left"
    seen = file.stat()
    halves().transpose(Image.Transpose.ROTATE_180).save(file)
    # Even with the date of the first one.
    os.utime(file, ns=(seen.st_atime_ns, seen.st_mtime_ns))
    assert reddest(drawn(cache, file)) == "right"


def test_an_image_is_drawn_once_and_only_its_owner_reads_it(
    cache, tmp_path, monkeypatch
):
    file = tmp_path / "a.png"
    halves().save(file)
    first = asyncio.run(cache.draw(file, "small"))
    (kept,) = cache.folder.iterdir()
    assert (cache.folder.stat().st_mode & 0o777, kept.stat().st_mode & 0o777) == (
        0o700,
        0o600,
    )
    monkeypatch.setattr(Images, "_run", None)
    assert asyncio.run(cache.draw(file, "small")) == first


def test_the_cache_keeps_what_was_looked_at_last(cache, tmp_path, monkeypatch):
    monkeypatch.setattr(images, "CACHE_SIZE", 3000)
    for name in "abcd":
        halves((80, 40 + ord(name))).save(tmp_path / name, "PNG")
        size = len(asyncio.run(cache.draw(tmp_path / name, "small")))
        assert 1000 < size < 1500
        asyncio.run(cache.draw(tmp_path / "a", "small"))
    assert sum(one.stat().st_size for one in cache.folder.iterdir()) <= 3000
    monkeypatch.setattr(Images, "_run", None)
    asyncio.run(cache.draw(tmp_path / "a", "small"))


def test_what_takes_too_long_is_stopped(cache, tmp_path, drawer, monkeypatch):
    monkeypatch.setattr(images, "PATIENCE", 0.5)
    here = tmp_path / "number"
    drawer(
        f"import os, time; open({str(here)!r}, 'w').write(str(os.getpid()));"
        " time.sleep(60)"
    )
    with pytest.raises(OSError, match="later"):
        drawn(cache, GROUP)
    with pytest.raises(ProcessLookupError):
        os.kill(int(here.read_text()), 0)
    assert list(cache.folder.iterdir()) == []


@pytest.mark.parametrize("name", ["KILL", "TERM", "SEGV", "XCPU"])
def test_only_what_the_document_did_is_held_against_it(
    cache, drawer, monkeypatch, name
):
    drawer(f"import os, signal; os.kill(os.getpid(), signal.SIG{name})")
    guilty = name in ("SEGV", "XCPU")
    with pytest.raises(Unreadable if guilty else OSError):
        drawn(cache, GROUP)
    # Not at once: the machine may still be short of memory.
    monkeypatch.setattr(images, "DRAWER", DRAWER)
    with pytest.raises(Unreadable if guilty else OSError):
        drawn(cache, GROUP)
    now = time.monotonic()
    monkeypatch.setattr(images.time, "monotonic", lambda: now + images.REST + 1)
    if guilty:
        with pytest.raises(Unreadable):
            drawn(cache, GROUP)
    else:
        assert drawn(cache, GROUP).size == (512, 352)


def test_a_full_disk_is_not_the_fault_of_the_document(cache, drawer, monkeypatch):
    drawer(f"raise SystemExit({DISK_FULL})")
    with pytest.raises(OSError, match="no room"):
        drawn(cache, GROUP)
    monkeypatch.setattr(images, "DRAWER", DRAWER)
    assert drawn(cache, GROUP).size == (512, 352)


ATTEMPTS = """
import ctypes, os, resource, signal, socket, sys
from geneacine import confine, draw
{before}
outside, folder = {outside!r}, {folder!r}
original = os.readlink("/proc/self/fd/0")
libc = ctypes.CDLL(None, use_errno=True)

def call(name, *arguments):
    if getattr(libc, name)(*arguments) < 0:
        raise OSError(ctypes.get_errno(), name)

reading = dict(
    open_other=lambda: open(outside).read(),
    open_folder=lambda: os.listdir(folder),
    open_settings=lambda: open(f"/proc/{{os.getppid()}}/environ").read(),
    open_memory=lambda: open(f"/proc/{{os.getppid()}}/maps").read(),
)
acting = dict(
    write_original=lambda: open(original, "ab"),
    write_document=lambda: open("/proc/self/fd/0", "ab"),
    write_python=lambda: open(sys.prefix + "/pyvenv.cfg", "ab"),
    create=lambda: open(folder + "/new", "w"),
    make=lambda: os.mkdir(folder + "/made"),
    delete=lambda: os.unlink(outside),
    rename=lambda: os.rename(outside, outside + "2"),
    link=lambda: os.symlink(outside, folder + "/link"),
    change_mode=lambda: os.chmod(outside, 0),
    change_mode_of_document=lambda: os.fchmod(0, 0),
    change_date=lambda: os.utime(outside),
    tcp=lambda: socket.create_connection(("127.0.0.1", {port}), 1),
    udp=lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM),
    unix=lambda: socket.socket(socket.AF_UNIX),
    pair=lambda: socket.socketpair(),
    signal=lambda: os.kill(os.getppid(), 0),
    fork=os.fork,
    run=lambda: os.execv("/bin/true", ["true"]),
    trace=lambda: call("ptrace", 16, os.getppid(), 0, 0),
    limits=lambda: resource.prlimit(os.getppid(), resource.RLIMIT_CORE),
    share=lambda: call("shmget", 1, 4096, 0o1600),
)

def attempt(document, size, page, turn, to, roomy, frame):
    assert document.read(3) == b"\\xff\\xd8\\xff"
    for name, act in {{**reading, **acting}}.items():
        try:
            act()
        except OSError as error:
            pass
        else:
            to.write(name.encode() + b" ")
    to.write(open("/proc/self/oom_score_adj", "rb").read() if {read} else b"end")

draw.draw = attempt
os._exit(draw.main(sys.argv[1:]))
"""


@pytest.fixture
def attempts(cache, tmp_path, drawer):
    """What a trapped document manages to do once it runs what it wants."""

    def run(before: str = "", read: bool = False) -> list[str]:
        outside = tmp_path / "private"
        outside.write_text("private")
        folder = tmp_path / "around"
        folder.mkdir()
        # Never one of the repository: without protection, it would be changed.
        trap = tmp_path / "trap.jpg"
        trap.write_bytes(GROUP.read_bytes())
        with socket.create_server(("127.0.0.1", 0)) as server:
            drawer(
                ATTEMPTS.format(
                    before=before,
                    outside=str(outside),
                    folder=str(folder),
                    port=server.getsockname()[1],
                    read=read,
                )
            )
            said = asyncio.run(cache.draw(trap, "small")).decode().split()
        assert trap.read_bytes() == GROUP.read_bytes()
        assert outside.read_text() == "private" and not [*folder.iterdir()]
        return said

    return run


needs_landlock = pytest.mark.skipif(
    not confine.landlock_version(), reason="this kernel has no Landlock"
)


@needs_landlock
def test_a_trapped_document_reaches_nothing(attempts):
    assert attempts() == ["end"]


def test_without_landlock_it_can_read_but_send_nothing(attempts):
    said = attempts("confine.landlock_version = lambda: 0", read=True)
    assert "open_other" in said
    # The last one: it ends first when the machine has no memory left.
    assert said[-1] == "1000"
    assert {*said[:-1]} <= {"open_other", "open_folder", "open_settings", "open_memory"}


@needs_landlock
def test_a_protection_that_fails_draws_nothing(attempts):
    with pytest.raises(OSError, match="later"):
        attempts("confine.RESTRICT_SELF = 9999")


def test_what_is_open_is_said_when_the_application_starts(
    tmp_path, monkeypatch, caplog
):
    for there, said in {
        ("landlock", "seccomp"): [],
        ("seccomp",): ["read files"],
        ("landlock",): ["use the network"],
        (): ["no document is drawn"],
    }.items():
        monkeypatch.setattr(confine, "protections", lambda there=there: there)
        caplog.clear()
        create_app(tmp_path)
        assert len(caplog.messages) == len(said)
        assert all(text in caplog.text for text in said)


REFUSED_BY_THE_KERNEL = """
import os, resource
from geneacine import confine
{without}
real = confine.libc.prctl
def prctl(what, *rest):
    if what == confine.SET_SECCOMP:
        confine.ctypes.set_errno(confine.errno.EINVAL)
        return -1
    return real(what, *rest)
class Libc:
    def __getattr__(self, name):
        return prctl if name == "prctl" else getattr(real_libc, name)
real_libc, confine.libc = confine.libc, Libc()
"""


@pytest.mark.parametrize("landlock", [True, False])
def test_what_is_found_when_the_kernel_refuses_seccomp(landlock):
    without = "" if landlock else "confine.landlock_version = lambda: 0"
    code = REFUSED_BY_THE_KERNEL.format(without=without) + (
        "try:\n    print(confine.confine())\n"
        "except confine.Unprotected:\n    print('nothing')"
    )
    said = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    there = landlock and confine.landlock_version()
    assert said.stdout.strip() == ("['landlock']" if there else "nothing"), said.stderr


def test_the_protections_of_this_machine_are_tried_for_real():
    there = ["landlock"] if confine.landlock_version() else []
    assert confine.protections() == [*there, "seccomp"]


def test_a_trapped_document_cannot_say_that_the_machine_is_unprotected(cache, drawer):
    drawer(f"raise SystemExit({images.UNPROTECTED})")
    for _ in range(2):
        with pytest.raises(Unreadable):
            drawn(cache, GROUP)
    assert not cache.unprotected


def test_without_any_protection_nothing_is_drawn(
    cache, drawer, client, data, monkeypatch
):
    monkeypatch.setattr(images, "protections", list)
    import_gramps(data, FAMILY)
    drawer(
        "import runpy, sys\n"
        "from geneacine import confine\n"
        "confine.landlock_version = lambda: 0\n"
        "confine.MACHINES = {}\n"
        f"sys.argv[0] = {str(DRAWER)!r}\n"
        f"runpy.run_path({str(DRAWER)!r}, run_name='__main__')\n"
    )
    with pytest.raises(images.Unprotected):
        drawn(cache, GROUP)
    assert not list(cache.folder.iterdir())
    answer = client.get("/api/document/image?id=O0001&size=small")
    assert answer.status_code == 503
    assert "ne sait pas se protéger" in answer.json()["detail"]
    # A PDF: what is known of it is still said.
    assert client.get("/api/document?id=O0004").json()["pages"] is None


@pytest.mark.parametrize("answer", ["", "-3", "2\n", "1234567890", "9" * 5000, "٣"])
def test_a_number_of_pages_is_only_a_number(cache, drawer, answer):
    """A trapped document may have taken over the process that counts."""
    drawer(f"import sys\nsys.stdout.buffer.write({answer.encode()!r})")
    for _ in range(2):
        with pytest.raises(Unreadable):
            asyncio.run(cache.count_pages(MEDIA / "actes" / "livret.pdf"))
    assert not list(cache.folder.iterdir())


@pytest.mark.parametrize("machine", confine.MACHINES)
def test_the_filter_of_calls_on_both_processors(machine):
    lines = confine._filter(machine)
    place = [*confine.MACHINES].index(machine)

    def answer(call, flags=0, on=confine.MACHINES[machine]):
        said = {confine.CALL: call, confine.MACHINE: on, confine.THIRD_ARGUMENT: flags}
        at = held = 0
        while True:
            what, true, false, value = lines[at]
            at += 1
            if what == confine.RETURN:
                return value
            if what == confine.LOAD:
                held = said[value]
            else:
                right = held == value if what == confine.EQUAL else held & value
                at += true if right else false

    for name, numbers in confine.ALLOWED.items():
        if numbers[place] is not None:
            assert answer(numbers[place]) == confine.ALLOW, name
    openat = confine.OPENAT[place]
    assert answer(openat, os.O_CLOEXEC) == confine.ALLOW
    assert answer(openat, os.O_RDWR) == answer(openat, os.O_CREAT) == confine.REFUSE
    # socket, kill, clone, execve; the numbers of another processor; io_uring_setup.
    refused = {"x86_64": (41, 62, 56, 59), "aarch64": (198, 129, 220, 221)}[machine]
    for call in (*refused, 0x40000000, 425, 9999):
        assert answer(call) == confine.REFUSE
    assert answer(0, on=0x40000003) == confine.KILL


def test_a_bounded_time_and_memory():
    code = """
import os, resource
from geneacine import draw
draw.limit(draw.MEMORY)
def refused(act):
    try: act()
    except (MemoryError, OSError): return True
print(refused(lambda: bytearray(draw.MEMORY)), refused(os.fork))
print(resource.getrlimit(resource.RLIMIT_CPU)[0] == draw.SECONDS)
"""
    said = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert said.stdout.split() == ["True"] * 3


def test_it_gets_neither_the_name_of_the_document_nor_our_settings(
    cache, tmp_path, drawer
):
    said = tmp_path / "said"
    drawer(
        f"import os, sys; open({str(said)!r}, 'w').write(repr((sys.argv[1:],"
        " {*os.environ} - {'LC_CTYPE'}, os.getcwd())))"
    )
    asyncio.run(cache.draw(GROUP, "small"))
    assert said.read_text() == "(['small', '1', '0'], set(), '/')"


def test_few_are_drawn_at_once_and_the_viewer_does_not_wait(cache, monkeypatch):
    working, most, order = {"small": 0, "large": 0}, {"small": 0, "large": 0}, []

    def slowly(self, work, file, how, options):
        lane = "small" if how[0] == "small" else "large"
        working[lane] += 1
        most[lane] = max(most[lane], working[lane])
        time.sleep(0.02)
        working[lane] -= 1
        order.append(how[0])
        return b""

    monkeypatch.setattr(Images, "_draw", slowly)

    async def everything():
        await asyncio.gather(
            *(cache.draw(GROUP, "small", page) for page in range(20)),
            *(cache.draw(GROUP, "screen", page) for page in range(3)),
        )

    asyncio.run(everything())
    assert most == {"small": 2, "large": 1}
    assert "screen" in order[:4]


def test_two_large_ones_are_never_drawn_together(cache, tmp_path, drawer):
    alone = tmp_path / "alone"
    drawer(f"""
import os, sys, time
if "--roomy" not in sys.argv: sys.exit({TOO_LARGE})
os.mkdir({str(alone)!r})
time.sleep(0.05)
os.rmdir({str(alone)!r})
print("drawn")
""")

    async def everything():
        sizes = ("small", "small", "screen", "full")
        return await asyncio.gather(
            *(cache.draw(GROUP, size, page) for page, size in enumerate(sizes))
        )

    assert asyncio.run(everything()) == [b"drawn\n"] * 4


def test_a_large_image_is_drawn_in_the_larger_memory(cache, tmp_path, monkeypatch):
    asked = []
    run = images._Work.run

    def seen(self, document, to, *arguments):
        asked.append(arguments[0])
        return run(self, document, to, *arguments)

    monkeypatch.setattr(images._Work, "run", seen)
    Image.new("1", (6000, 5000), 1).save(tmp_path / "a.png")
    assert drawn(cache, tmp_path / "a.png").size == (512, 427)
    assert asked == ["small", "--roomy"]


def test_a_large_jpeg_is_large_only_when_it_is_decoded_whole(
    cache, tmp_path, monkeypatch
):
    asked = []
    run = images._Work.run

    def seen(self, document, to, *arguments):
        asked.append(arguments[0])
        return run(self, document, to, *arguments)

    monkeypatch.setattr(images._Work, "run", seen)
    file = tmp_path / "a.jpg"
    Image.new("RGB", (7400, 5000), "red").save(file, progressive=True)
    assert drawn(cache, file, "screen").size == (2000, 1351)
    assert asked == ["screen"]
    drawn(cache, file, "full")
    assert asked == ["screen", "full", "--roomy"]
    # Without the room it needs, it says that it is damaged: it is tried with more.
    asked.clear()
    file.write_bytes(file.read_bytes()[:-20_000])
    with pytest.raises(Unreadable):
        drawn(cache, file)
    assert asked == ["small", "--roomy"]


def test_those_who_left_hold_no_file_and_stop_what_was_drawn(cache, tmp_path, drawer):
    here = tmp_path / "numbers"
    drawer(
        f"import os, time; open({str(here)!r}, 'a').write(f'{{os.getpid()}} ');"
        " time.sleep(60)"
    )

    async def everything():
        before = len(os.listdir("/proc/self/fd"))
        asked = [
            asyncio.create_task(cache.draw(GROUP, "small", page)) for page in range(300)
        ]
        async with asyncio.timeout(20):
            while not here.exists() or len(here.read_text().split()) < 2:
                await asyncio.sleep(0.01)
            # The two that are drawn, the threads and nothing for those who wait.
            assert len(os.listdir("/proc/self/fd")) < before + 60
            for one in asked:
                one.cancel()
            await asyncio.wait(asked)
        assert cache.lanes["small"].free == 2
        assert len(os.listdir("/proc/self/fd")) <= before + 2

    asyncio.run(everything())
    numbers = here.read_text().split()
    assert len(numbers) == 2
    for number in numbers:
        with pytest.raises(ProcessLookupError):
            os.kill(int(number), 0)
    assert list(cache.folder.iterdir()) == []
    assert not cache.refused and not cache.resting


def test_a_folder_that_became_a_link_leads_nowhere(cache, tmp_path):
    folder, outside = tmp_path / "documents" / "sub", tmp_path / "outside"
    folder.mkdir(parents=True)
    outside.mkdir()
    for place in (folder, outside):
        halves().save(place / "a.png")
    assert drawn(cache, folder / "a.png")
    folder.rename(tmp_path / "moved")
    folder.symlink_to(outside)
    with pytest.raises(FileNotFoundError):
        drawn(cache, folder / "a.png")


def test_only_our_images_are_deleted_to_make_room(cache, tmp_path, monkeypatch):
    monkeypatch.setattr(images, "CACHE_SIZE", 0)
    cache.folder.mkdir()
    letter, left = cache.folder / "letter.jpg", cache.folder / "brouillon-abc"
    for file in (letter, left):
        file.write_bytes(b"of somebody")
        os.utime(file, (0, 0))
    halves().save(tmp_path / "a.png")
    drawn(cache, tmp_path / "a.png")
    assert [*cache.folder.iterdir()] == [letter]


def test_every_page_of_a_tiff_and_of_a_gif(cache, tmp_path):
    first, second = halves((200, 100)), halves((60, 90)).transpose(Image.ROTATE_180)
    for name in ("a.tif", "a.gif"):
        file = tmp_path / name
        first.save(file, save_all=True, append_images=[second])
        assert asyncio.run(cache.count_pages(file)) == 2
        assert reddest(drawn(cache, file)) == "left"
        with pytest.raises(Unreadable):
            drawn(cache, file, page=3)
    page = drawn(cache, tmp_path / "a.tif", page=2)
    assert (page.size, reddest(page)) == ((60, 90), "right")
    second.save(tmp_path / "one.tif")
    assert asyncio.run(cache.count_pages(tmp_path / "one.tif")) == 1


def test_what_was_written_in_a_form_is_seen(cache, tmp_path):
    form = """%PDF-1.7
1 0 obj <</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R]/NeedAppearances true
 /DA(/Helv 40 Tf 0 g)/DR<</Font<</Helv 5 0 R>>>>>>>> endobj
2 0 obj <</Type/Pages/Kids[3 0 R]/Count 1>> endobj
3 0 obj <</Type/Page/Parent 2 0 R/MediaBox[0 0 300 100]/Annots[4 0 R]>> endobj
4 0 obj <</Type/Annot/Subtype/Widget/FT/Tx/T(name)/V(Valbrume)/Rect[10 10 290 90]
 /F 4/DA(/Helv 40 Tf 0 g)/P 3 0 R>> endobj
5 0 obj <</Type/Font/Subtype/Type1/BaseFont/Helvetica>> endobj
trailer <</Root 1 0 R>>
%%EOF"""
    file = tmp_path / "form.pdf"
    file.write_text(form)
    darkest, _ = drawn(cache, file).convert("L").getextrema()
    assert darkest < 60


def test_xmp_and_text_of_a_png_stay_here(cache, tmp_path):
    said = PngImagePlugin.PngInfo()
    said.add_text("Comment", PLACE.decode())
    file = tmp_path / "a.png"
    halves().save(file, pnginfo=said)
    assert PLACE in file.read_bytes()
    assert PLACE not in asyncio.run(cache.draw(file, "small"))


def test_exif_orientation_survives_mode_conversion(cache, tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    kinds = {"a.png": "RGBA", "a.webp": "RGBA", "cmyk.jpg": "CMYK", "a.tif": "RGB"}
    for name, mode in kinds.items():
        file = tmp_path / name
        halves().convert(mode).save(file, exif=exif)
        shown = drawn(cache, file, "full")
        assert (name, shown.size, reddest(shown)) == (name, (40, 80), "top")


def test_an_image_whose_metadata_mentions_pdf_is_still_drawn(cache, tmp_path):
    file = tmp_path / "a.jpg"
    halves().save(file, comment=b"%PDF-1.7")
    assert asyncio.run(cache.count_pages(file)) == 1
    assert reddest(drawn(cache, file)) == "left"


def test_the_latest_thumbnails_are_drawn_first(cache):
    started, gate = [], asyncio.Event()

    async def worker(number: int) -> None:
        async with cache.lanes["small"]:
            started.append(number)
            if number < 2:
                await gate.wait()

    async def run() -> None:
        tasks = [asyncio.create_task(worker(n)) for n in range(6)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(*tasks)

    asyncio.run(run())
    assert started == [0, 1, 5, 4, 3, 2]
