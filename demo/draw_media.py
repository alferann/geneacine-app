# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=12"]
# ///
"""Draw the pictures of the invented family. No photograph, no real record.

    npm --prefix frontend ci
    uv run demo/draw_media.py && python3 demo/build_family.py

The first one brings the font of the page that one can read, which is one of those of
the interface. The last one writes their checksums in famille.gramps.
"""

import random
from itertools import chain
from pathlib import Path

import register
from build_family import FACES, MEDIA, PICTURES
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).parents[1] / "frontend/node_modules/@fontsource-variable"
HAND = FONTS / "newsreader/files/newsreader-latin-wght-italic.woff2"
PAPER, INK, SKIN = "#e9dcc0", "#4a3a2a", "#d9bf9b"
SKY, WALL, ROOF = "#ddd2ba", "#b7a27e", "#7d6547"
CLOTHES = {8: "#4b4036", 9: "#6e5a48", 4: "#8d7a62"}


def person(draw, box, clothes, hair=INK, bun=False):
    """A bust whose face fills the box."""
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    middle = (left + right) / 2
    shoulders = (middle - width * 1.1, bottom - height * 0.05)
    draw.rounded_rectangle(
        (*shoulders, middle + width * 1.1, bottom + height * 2.6), width * 0.6, clothes
    )
    neck = (middle - width * 0.2, bottom - height * 0.2)
    draw.rectangle((*neck, middle + width * 0.2, bottom + height * 0.12), SKIN)
    if bun:
        bump = (middle - width * 0.25, top - height * 0.22)
        draw.ellipse((*bump, middle + width * 0.25, top + height * 0.2), hair)
    draw.ellipse((left, top - height * 0.06, right, bottom - height * 0.2), hair)
    face = (left + width * 0.08, top + height * 0.12, right - width * 0.08, bottom)
    draw.ellipse(face, SKIN)
    for side in (-1, 1):
        x, y, r = middle + side * width * 0.2, top + height * 0.5, width * 0.045
        draw.ellipse((x - r, y - r, x + r, y + r), INK)
    smile = (middle - width * 0.18, top + height * 0.6)
    draw.arc((*smile, middle + width * 0.18, top + height * 0.82), 20, 160, INK, 3)


def house(draw, x, y, size):
    draw.rectangle((x, y, x + size, y + size * 0.7), WALL)
    roof = (x - size * 0.08, y), (x + size / 2, y - size * 0.45), (x + size * 1.08, y)
    draw.polygon(roof, ROOF)
    draw.rectangle(
        (x + size * 0.4, y + size * 0.3, x + size * 0.6, y + size * 0.7), INK
    )
    for at in (0.12, 0.7):
        window = (
            x + size * at,
            y + size * 0.18,
            x + size * (at + 0.18),
            y + size * 0.4,
        )
        draw.rectangle(window, SKY)


def portrait():
    image = Image.new("RGB", (900, 1200), "#cdbd9d")
    draw = ImageDraw.Draw(image)
    draw.ellipse((90, 90, 810, 1110), "#ded1b5")
    person(draw, (300, 300, 600, 700), "#5a4a3c", bun=True)
    draw.ellipse((425, 760, 475, 810), "#b08d4f")
    return image.filter(ImageFilter.GaussianBlur(1.2))


def family():
    width, height = 1600, 1100
    image = Image.new("RGB", (width, height), SKY)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, height * 0.7, width, height), "#a89a76")
    house(draw, 330, 330, 900)
    for n, (x1, y1, x2, y2) in FACES.items():
        box = (x1 * width / 100, y1 * height / 100, x2 * width / 100, y2 * height / 100)
        person(draw, box, CLOTHES[n], bun=n == 9)
    return image.filter(ImageFilter.GaussianBlur(1.2))


def village():
    image = Image.new("RGB", (1500, 950), SKY)
    draw = ImageDraw.Draw(image)
    draw.ellipse((-300, 380, 900, 1300), "#a39a78")
    draw.ellipse((600, 430, 1900, 1400), "#958b69")
    for x, y, size in (
        (180, 560, 170),
        (420, 610, 200),
        (900, 600, 180),
        (1150, 660, 210),
    ):
        house(draw, x, y, size)
    draw.rectangle((690, 330, 790, 680), WALL)
    draw.polygon(((675, 330), (740, 130), (805, 330)), ROOF)
    draw.text((40, 880), "VALBRUME - le bourg", INK, ImageFont.load_default(40))
    return image


def record(title, seed):
    """A page of writing that nobody can read, under a title that one can."""
    image = Image.new("RGB", (1000, 1400), PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((120, 70), title, INK, ImageFont.load_default(44))
    draw.line((250, 160, 250, 1330), "#b9a27a", 3)
    hand = random.Random(seed)  # noqa: S311
    for y in range(200, 1300, 48):
        x = 280 + hand.random() * 30
        while x < 880 and (y // 48) % 7:
            word = 30 + hand.random() * 90
            points = [
                (x + step * 7, y + hand.uniform(-11, 11))
                for step in range(int(word / 7))
            ]
            draw.line(points, INK, 2, "curve")
            x += word + 18
    return image


def readable():
    """The page that register.py describes: each line fills its box."""
    image = Image.new("RGB", register.SIZE, PAPER)
    draw = ImageDraw.Draw(image)
    draw.text((120, 70), register.HEADING, INK, ImageFont.truetype(HAND, 50))
    draw.line((250, 160, 250, 1330), "#b9a27a", 3)
    font = ImageFont.truetype(HAND, 60)
    for row, where, text, *_ in chain(*register.ACTS.values()):
        left, top, right, bottom = register.box_of(row, where)
        start, _, end, _ = font.getbbox(text)
        line = Image.new("L", (end - start, sum(font.getmetrics())))
        ImageDraw.Draw(line).text((-start, 0), text, 255, font)
        line = line.resize((right - left, bottom - top), Image.Resampling.LANCZOS)
        image.paste(INK, (left, top), line)
    return image


def wedding():
    """People before a church, in a long picture."""
    image = Image.new("RGB", (1600, 800), SKY)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 560, 1600, 800), "#a89a76")
    draw.rectangle((560, 120, 1040, 600), WALL)
    draw.polygon(((520, 120), (800, -60), (1080, 120)), ROOF)
    draw.ellipse((700, 330, 900, 530), INK)
    draw.rectangle((700, 430, 900, 600), INK)
    for place, clothes in enumerate(("#6e5a48", "#3c352d", "#f1e9d8", "#8d7a62")):
        x = 380 + place * 220
        person(draw, (x, 330, x + 110, 480), clothes, bun=place % 2 == 0)
    return image.filter(ImageFilter.GaussianBlur(1.2)).convert("L")


def telegram():
    """A strip much wider than high."""
    image = Image.new("RGB", (1500, 330), "#d8c79e")
    draw = ImageDraw.Draw(image)
    draw.rectangle((24, 24, 1476, 306), outline="#8a7750", width=4)
    draw.text((60, 50), "TELEGRAMME", "#7a3b2e", ImageFont.load_default(52))
    said = "BIEN ARRIVES STOP TEMPS CLAIR STOP LETTRE SUIT"
    draw.rectangle((60, 160, 1420, 250), PAPER)
    draw.text((84, 178), said, INK, ImageFont.load_default(44))
    return image


def mill():
    """As a telephone keeps it: lying down, with a note that says how to hold it."""
    image = Image.new("RGB", (900, 1200), SKY)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 900, 900, 1200), "#8fa3a3")
    house(draw, 230, 480, 560)
    draw.ellipse((90, 620, 430, 960), outline=INK, width=22)
    for x, y in ((260, 620), (90, 790), (140, 670), (380, 670)):
        draw.line((x, y, 520 - x, 1580 - y), INK, 12)
    return image.filter(ImageFilter.GaussianBlur(1)).transpose(Image.ROTATE_90)


def hat():
    image = Image.new("RGB", (640, 860), "#b9ab8d")
    draw = ImageDraw.Draw(image)
    draw.ellipse((50, 50, 590, 810), "#d6c9ac")
    person(draw, (215, 270, 425, 560), "#3f372f")
    draw.ellipse((150, 270, 490, 330), INK)
    draw.rounded_rectangle((225, 150, 415, 300), 40, INK)
    return image.filter(ImageFilter.GaussianBlur(1.2)).convert("L")


def census():
    """Two pages of a table, side by side."""
    image = Image.new("RGB", (1600, 1080), PAPER)
    draw = ImageDraw.Draw(image)
    hand = random.Random(4)  # noqa: S311
    for left in (50, 830):
        draw.text((left + 180, 36), "Valbrume 1936", INK, ImageFont.load_default(36))
        for x in (0, 70, 330, 520, 620, 720):
            draw.line((left + x, 110, left + x, 1040), "#b9a27a", 2)
        for y in range(110, 1041, 31):
            draw.line((left, y, left + 720, y), "#b9a27a", 1)
        for y in range(125, 1030, 31):
            for x, end in ((82, 310), (342, 500), (532, 600)):
                points = [
                    (left + at, y + hand.uniform(-7, 7))
                    for at in range(x, int(x + (end - x) * hand.uniform(0.4, 1)), 6)
                ]
                draw.line(points, INK, 2, "curve")
    draw.line((800, 0, 800, 1080), "#8a7750", 6)
    return image


def main():
    files = {number: MEDIA / path for number, (path, _, _) in PICTURES.items()}
    for file in files.values():
        file.parent.mkdir(parents=True, exist_ok=True)
    portrait().save(files["O0000"], quality=80)
    family().save(files["O0001"], quality=80)
    village().save(files["O0002"], quality=80)
    readable().quantize(16).save(files["O0003"], optimize=True)
    wedding().save(files["O0006"], quality=75)
    telegram().quantize(16).save(files["O0007"], optimize=True)
    # Turned, and with a place that must never leave the server.
    taken = Image.Exif()
    taken[0x0112] = 6
    taken.get_ifd(0x8825).update({1: "N", 2: (45.0, 42.0, 36.0)})
    mill().save(files["O0008"], quality=75, exif=taken)
    contract = record("Contrat de mariage", 5)
    contract.quantize(16).save(files["O0009"], optimize=True)
    hat().save(files["O0010"], quality=75)
    census().save(files["O0011"], quality=60)
    booklet = [record("Livret de famille", 2), record("Enfants", 3)]
    booklet[0].save(files["O0004"], save_all=True, append_images=booklet[1:])


if __name__ == "__main__":
    main()
