"""Keep, of the CLDR of Unicode, the names of the regions that areas.py speaks of.

Run by region_names.sh, never by the application:

    python3 -I scripts/region_names.py CORE.ZIP FILE_TO_WRITE

What it reads was downloaded: it is only data. For each ISO 3166-2 code, it writes the
region that it is in, if any, then its names, the French one first.
"""

import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

COUNTRIES = """
at be bg by ch cz de dk dz eg es fi fr gb gr hr hu ie il it jo lb lt ly ma nl no pl ps pt
ro rs ru se sk sy tn tr ua
""".split()
# How a label can have been written: the French name is the one that is shown.
LANGUAGES = """
fr en de it es pt nl da sv no fi is et lv lt pl cs sk hu ro bg hr sl sr_Latn sr sq mk el
tr ru uk be ca eu gl ga cy ar he hy
""".split()
NAME = re.compile(r'<subdivision type="(\w+)"[^>]*>([^<]*)<')
# "Provincia di", "County": a word that so many names of a language begin or end with
# only says what kind of region it is.
KIND = 10
LINK = re.compile(r"^(?:\w{1,3}(?: |[’'])){1,2}")
GROUP = re.compile(r'<subgroup type="(\w+)" contains="([^"]*)"')


def main(source: Path, target: Path) -> None:
    with zipfile.ZipFile(source) as pack:

        def read(name: str) -> str:
            return pack.read(f"common/{name}.xml").decode()

        groups = dict(GROUP.findall(read("supplemental/subdivisions")))
        said = [dict(NAME.findall(read(f"subdivisions/{one}"))) for one in LANGUAGES]
    found = {}
    for country in COUNTRIES:
        left = [(code, None) for code in groups.get(country.upper(), "").split()]
        for code, inside in left:
            # A small figure tells two homonyms apart.
            names = [re.sub("[²³]", "", one[code]) for one in said if code in one]
            if names:
                found[code] = [inside, *dict.fromkeys(names)]
            left += [(part, code) for part in groups.get(code, "").split()]
    add_short(found, [{k: v for k, v in one.items() if k in found} for one in said])
    lines = ",\n".join(
        f"{json.dumps(code)}:{json.dumps(one, ensure_ascii=False)}"
        for code, one in found.items()
    )
    # Whole or not at all: nobody would fetch it again.
    beside = target.with_suffix(".part")
    beside.write_text(f"{{\n{lines}\n}}\n")
    beside.replace(target)


def add_short(found: dict[str, list], said: list[dict[str, str]]) -> None:
    """The names without their kind: a label rather says "Palermo", or "Clare"."""
    short = defaultdict(set)
    for names in said:
        ends = [
            Counter(name.split()[at].casefold() for name in names.values())
            for at in (0, -1)
        ]
        for code, name in names.items():
            first, *others = name.split()
            if others and ends[0][first.casefold()] >= KIND:
                short[code].add(LINK.sub("", " ".join(others)))
            if others and ends[1][others[-1].casefold()] >= KIND:
                short[code].add(" ".join([first, *others[:-1]]))
    # "Holland" would be the north as much as the south.
    owners = defaultdict(set)
    for code, (inside, *names) in found.items():
        for name in {*names, *short[code]}:
            owners[code[:2], inside, name.casefold()].add(code)
    for code, (inside, *names) in found.items():
        found[code] += [
            name
            for name in sorted(short[code] - {*names})
            if len(name) > 2 and len(owners[code[:2], inside, name.casefold()]) == 1
        ]


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
