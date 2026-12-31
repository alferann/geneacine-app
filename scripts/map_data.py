"""Draw the background of the map from Natural Earth: lighter, and only what is shown.

Run by map_data.sh, never by the application:

    python3 -I scripts/map_data.py FOLDER_OF_THE_DOWNLOADS FOLDER_TO_WRITE

What it reads was downloaded: it is only data. It writes GeoJSON, that MapLibre reads.
"""

import json
import sys
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

# In degrees. 0.004 is 400 m: a pixel and a half at the zoom that shows a département.
# Elsewhere four times less: the map must stay light, and still says where one is.
EUROPE, DETAIL, FAR_DETAIL = (-25, 30, 45, 72), 0.004, 0.016
# The coordinates are kept to 100 m.
DIGITS = 3
# A smaller island or lake, in details, is hardly a pixel wide.
SMALLEST = 3
# From which zoom each thing is worth showing; beyond the last one, it is left out.
RIVERS, LAKES, REGIONS, TOWNS = 7.1, 7, 8.1, 7
FAR = 5.9

Line = list[tuple[float, float]]


def main(source: Path, target: Path) -> None:
    def read(name: str) -> list[dict]:
        found = json.loads((source / name / "data.json").read_text())["features"]
        return [
            {key.lower(): value for key, value in one["properties"].items()}
            | {"parts": parts(one["geometry"])}
            for one in found
            if one["geometry"] and one["geometry"]["coordinates"]
        ]

    if (source / "land").exists():
        shapes(read, target)
    if (source / "populated_places").exists():
        names(read, target)


def shapes(read: Callable[[str], list[dict]], target: Path) -> None:
    land = [part for one in read("land") for part in one["parts"]]
    write(target / "land.json", [polygons(land)])
    lakes, rivers, borders = (defaultdict(list) for _ in range(3))
    for one in worth(read("lakes") + read("lakes_europe"), LAKES):
        lakes[int(one["min_zoom"] or 0)] += one["parts"]
    for one in worth(read("rivers_lake_centerlines") + read("rivers_europe"), RIVERS):
        if "River" in one["featurecla"]:
            rivers["river", int(one["min_zoom"] or 0)] += one["parts"]
    write(
        target / "water.json",
        [
            *(
                polygons(all_lakes, zoom=zoom)
                for zoom, all_lakes in sorted(lakes.items())
            ),
            *lines(rivers),
        ],
    )
    for one in read("admin_0_boundary_lines_land"):
        borders["country", 0] += one["parts"]
    for one in worth(read("admin_1_states_provinces_lines"), REGIONS):
        borders["region", max(4, int(one["min_zoom"]))] += one["parts"]
    write(target / "borders.json", lines(borders))
    write(
        target / "countries.json",
        [
            # Their codes: the browser names them in French.
            point("country", one["iso_a2_eh"], one["label_x"], one["label_y"], zoom)
            for one in read("admin_0_countries")
            if (zoom := one["min_label"]) <= 7 and one["iso_a2_eh"] != "-99"
        ],
    )


def names(read: Callable[[str], list[dict]], target: Path) -> None:
    """The regions and the towns. Not in the repository: see map_data.sh."""
    regions = [
        point("region", name, one["longitude"], one["latitude"], zoom)
        for one in read("admin_1_states_provinces")
        if (name := one["name_fr"] or one["name"])
        if (zoom := max(5, one["min_label"])) <= 9
    ]
    towns = [
        point("town", one["name_fr"] or one["name"], *one["parts"][0], zoom)
        for one in sorted(read("populated_places"), key=lambda one: -one["pop_max"])
        if (zoom := max(4, one["min_zoom"])) <= TOWNS
    ]
    write(target / "names.json", regions + towns)


def parts(geometry: dict) -> list:
    """The lines, the polygons or the points that it is made of."""
    inside = geometry["coordinates"]
    return inside if geometry["type"].startswith("Multi") else [inside]


def worth(features: list[dict], last: float) -> list[dict]:
    """Those that a zoom shows. Far from Europe, only the main ones."""

    def is_near(one: dict) -> bool:
        first = one["parts"][0]
        while isinstance(first[0], list):
            first = first[0]
        return detail(first) == DETAIL

    return [
        one
        for one in features
        if (one["min_zoom"] or 0) <= (last if is_near(one) else FAR)
    ]


def lines(found: dict[tuple[str, int], list[Line]]) -> list[dict]:
    return [
        feature("MultiLineString", simpler(parts), kind=kind, zoom=zoom)
        for (kind, zoom), parts in sorted(found.items())
    ]


def polygons(parts: list[list[Line]], **properties: float) -> dict:
    found = []
    for outside, *holes in parts:
        if (drawn := simpler([outside], closed=True)) and size(outside) >= SMALLEST:
            kept = [hole for hole in holes if size(hole) >= SMALLEST]
            found.append(drawn + simpler(kept, closed=True))
    return feature("MultiPolygon", found, **properties)


def detail(place: tuple[float, float]) -> float:
    west, south, east, north = EUROPE
    near = west <= place[0] <= east and south <= place[1] <= north
    return DETAIL if near else FAR_DETAIL


def size(ring: Line) -> float:
    across = max(max(axis) - min(axis) for axis in zip(*ring, strict=True))
    return across / detail(ring[0])


def simpler(lines: list[Line], closed: bool = False) -> list[Line]:
    found = []
    for line in lines:
        rounded = [[round(x, DIGITS), round(y, DIGITS)] for x, y, *_ in thin(line)]
        kept = [p for i, p in enumerate(rounded) if not i or p != rounded[i - 1]]
        if len(kept) >= (4 if closed else 2):
            found.append(kept)
    return found


def thin(line: Line) -> Line:
    """Douglas and Peucker: only the points that change the shape."""
    kept, left = {0, len(line) - 1}, [(0, len(line) - 1)]
    while left:
        first, last = left.pop()
        far, most = 0.0, None
        for i in range(first + 1, last):
            away = distance(line[i], line[first], line[last]) / detail(line[i])
            if away > far:
                far, most = away, i
        if far > 1:
            kept.add(most)
            left += [(first, most), (most, last)]
    return [line[i] for i in sorted(kept)]


def distance(point: Line, start: Line, stop: Line) -> float:
    (x, y), (x1, y1), (x2, y2) = point[:2], start[:2], stop[:2]
    along, up = x2 - x1, y2 - y1
    length = along * along + up * up
    part = ((x - x1) * along + (y - y1) * up) / length if length else 0
    part = min(1, max(0, part))
    return ((x - x1 - part * along) ** 2 + (y - y1 - part * up) ** 2) ** 0.5


def point(kind: str, name: str, x: float, y: float, zoom: float) -> dict:
    where = [round(x, DIGITS - 1), round(y, DIGITS - 1)]
    return feature("Point", where, kind=kind, name=name, zoom=round(zoom, 1))


def feature(shape: str, coordinates: list, **properties: str | float) -> dict:
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": {"type": shape, "coordinates": coordinates},
    }


def write(file: Path, features: list[dict]) -> None:
    # One line for each: what changes from one version to the next can be read.
    lines = ",\n".join(
        json.dumps(one, ensure_ascii=False, separators=(",", ":")) for one in features
    )
    file.write_text(f'{{"type":"FeatureCollection","features":[\n{lines}\n]}}\n')


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
