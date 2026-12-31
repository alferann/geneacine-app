"""Draws one document as a clean JPEG, in a process of its own that has little room.

Run by images.py. The decoders of images and PDF are the most exposed code of all: a
file made to trap them finds itself in a process that has a bounded time and memory, and
that confine.py has closed: see there what it can still reach.

    draw.py [--roomy] small|screen|full|sent PAGE TURN < document > image.jpg
    draw.py [--roomy] face|part PAGE TURN X1 Y1 X2 Y2 < document > image.jpg
    draw.py [--roomy] pages < document            writes how many pages it has

The document is the standard input: its name is not given, nor seen in the list of the
processes. A trapped document could still find it, and whether a file whose name it
guesses exists: it has nowhere to send them but the image, that only the user sees, and
the model that the user asked to read this part of it.
PAGE starts at 1 and TURN is in degrees, clockwise. A part is what is between two
corners, in percent of the upright image before it is turned. A face is a square: its
middle.
"""

import errno
import math
import os
import resource
import sys
from collections.abc import Sequence

# What it ends with: not a document that can be shown, no room to write the image, to be
# done again with --roomy, or nothing here to close the doors with.
UNREADABLE, DISK_FULL, TOO_LARGE, UNPROTECTED = 3, 4, 5, 6
# The longest side in pixels, and the quality of the JPEG.
SIZES = {
    "small": (512, 80),
    "screen": (2000, 85),
    "full": (8000, 90),
    "face": (320, 82),
    # What a model is to read.
    "part": (2000, 85),
}
# A photo that the user sends: what is drawn is all that is kept of it.
SIZES["sent"] = SIZES["full"]
# A page of PDF has no size in pixels: this is a sheet of A4 at more than 300 dpi.
SHARPEST_PDF = 4000
# As they are known by Pillow. SVG is not there: it is a program, not an image.
FORMATS = ("JPEG", "PNG", "WEBP", "TIFF", "GIF")
TIFF_STARTS = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
# Those that can have several pages, beside PDF.
SEVERAL = (*TIFF_STARTS, b"GIF8")
# Standard image headers: a photo whose metadata mentions "%PDF-" is still an image.
IMAGE_STARTS = (*SEVERAL, b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF")
# The largest telephones make 108 million. Read from the header, before decoding.
PIXELS = 110_000_000
# Most documents fit in the first memory. The others are drawn one at a time.
MEMORY, ROOMY = 500 * 2**20, 1_200 * 2**20
MODEST = 25_000_000
SECONDS = 15
LARGEST_ANSWER = 64 * 2**20


def limit(memory: int) -> None:
    for what, most, end in (
        (resource.RLIMIT_AS, memory, memory),
        # First a signal that says why, then the one that nothing stops.
        (resource.RLIMIT_CPU, SECONDS, SECONDS + 1),
        (resource.RLIMIT_FSIZE, LARGEST_ANSWER, LARGEST_ANSWER),
        (resource.RLIMIT_CORE, 0, 0),
        (resource.RLIMIT_NPROC, 0, 0),
    ):
        resource.setrlimit(what, (most, end))
    # The answers of the application come first.
    os.nice(5)
    # When the memory of the machine is full, this process ends and not another one.
    with open("/proc/self/oom_score_adj", "w") as file:
        file.write("1000")


def draw(
    document,
    size: str,
    page: int,
    turn: int,
    to,
    roomy: bool = True,
    frame: Sequence[float] = (),
) -> None:
    from PIL import Image, ImageOps

    most, quality = SIZES[size]
    longest = most
    if frame:
        # The whole image is as much larger as the frame is small.
        side = min(frame[2] - frame[0], frame[3] - frame[1])
        longest = min(math.ceil(most * 100 / side), SIZES["full"][0])
    large = False
    if is_pdf(document):
        if size == "sent":
            raise ValueError
        # PDFium leaves out in silence an image for which it has no memory.
        if not roomy:
            raise MemoryError
        image = draw_page(document, page, min(longest, SHARPEST_PDF))
    else:
        image = open_image(document)
        _check(image)
        if page > 1:
            image.seek(page - 1)
            _check(image)
        # A JPEG is decoded straight away at a half, a quarter or an eighth.
        large = image.width * image.height > MODEST
        image.draft(None, (longest, longest))
        if image.width * image.height > MODEST and not roomy:
            raise MemoryError
    try:
        image.load()
    except OSError:
        # A progressive JPEG is held whole all the same, and says that it is damaged
        # when it has no room.
        if large and not roomy:
            raise MemoryError from None
        raise
    # Some conversions lose it. Decoded, a TIFF is upright and no longer has one.
    orientation = image.getexif().get(0x0112)
    if image.mode.startswith("I;16"):
        image = image.convert("I").point(lambda level: level / 256).convert("L")
        image.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    elif image.has_transparency_data:
        # Shrink before compositing so a large transparent image fits in memory.
        image = image.convert("RGBA")
        image.thumbnail((longest, longest), Image.Resampling.LANCZOS)
        paper = Image.new("RGB", image.size, "white")
        paper.paste(image, mask=image.getchannel("A"))
        image = paper
    else:
        if image.mode not in ("RGB", "L"):
            image = image.convert("L" if image.mode == "1" else "RGB")
        image.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    if orientation in range(2, 9):
        image.getexif()[0x0112] = orientation
        image = ImageOps.exif_transpose(image)
    if frame:
        ends = zip(frame, (image.width, image.height) * 2, strict=True)
        x1, y1, x2, y2 = (round(at * whole / 100) for at, whole in ends)
        x1, y1 = min(x1, image.width - 1), min(y1, image.height - 1)
        image = image.crop((x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)))
        if size == "face":
            square = (min(most, *image.size),) * 2
            image = ImageOps.fit(image, square, Image.Resampling.LANCZOS)
        else:
            image.thumbnail((most, most), Image.Resampling.LANCZOS)
    if turn:
        # Pillow counts the other way round.
        image = image.transpose(Image.Transpose[f"ROTATE_{360 - turn}"])
    # Where and when it was taken, comments, a second image: nothing follows.
    image.info.clear()
    image.save(to, "JPEG", quality=quality)


def open_image(document):
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = PIXELS
    return Image.open(document, formats=FORMATS)


def _check(image) -> None:
    """Each page of a TIFF has a size of its own."""
    if image.width * image.height > PIXELS:
        raise ValueError


def is_pdf(document) -> bool:
    start = _start(document)
    return not start.startswith(IMAGE_STARTS) and b"%PDF-" in start


def has_pages(document) -> bool:
    """Whether it is worth counting them."""
    return _start(document).startswith(SEVERAL) or is_pdf(document)


def _start(document) -> bytes:
    start = document.read(1024)
    document.seek(0)
    return start


def open_pdf(document):
    from pypdfium2 import PdfDocument

    pdf = PdfDocument(document)
    # Before anything else is read, or what was written in its form stays blank.
    pdf.init_forms()
    return pdf


def draw_page(document, page: int, longest: int):
    sheet = open_pdf(document)[page - 1]
    width, height = sheet.get_size()
    if not (width > 0 and height > 0):
        raise ValueError
    # A ribbon would otherwise be thinner than a pixel.
    scale = longest / max(width, height)
    return sheet.render(scale=scale).to_pil()


def count_pages(document) -> int:
    if is_pdf(document):
        return len(open_pdf(document))
    return open_image(document).n_frames


def main(arguments: list[str]) -> int:
    roomy = arguments[0] == "--roomy"
    what, *how = arguments[roomy:]
    limit(ROOMY if roomy else MEMORY)
    # Not decoded yet: the libraries are only made ready before the doors close.
    from PIL import (  # noqa: F401
        GifImagePlugin,
        JpegImagePlugin,
        PngImagePlugin,
        TiffImagePlugin,
        WebPImagePlugin,
    )
    from pypdfium2 import PdfDocument  # noqa: F401

    from geneacine.confine import Unprotected, confine

    try:
        confine()
    except Unprotected:
        return UNPROTECTED
    document = sys.stdin.buffer
    try:
        if what == "pages":
            print(count_pages(document), end="")
        else:
            page, turn = map(int, how[:2])
            frame = [float(at) for at in how[2:]]
            draw(document, what, page, turn, sys.stdout.buffer, roomy, frame)
        sys.stdout.flush()
    except MemoryError:
        return UNREADABLE if roomy else TOO_LARGE
    except Exception as error:
        # What it says could quote the document: only the code leaves this process.
        full = isinstance(error, OSError) and error.errno in (
            errno.ENOSPC,
            errno.EDQUOT,
        )
        return DISK_FULL if full else UNREADABLE
    return 0


if __name__ == "__main__":
    # Without closing the libraries: a damaged document could make them fail.
    os._exit(main(sys.argv[1:]))
