"""What a site asks of programs, in its `robots.txt` (RFC 9309).

The browser says that it is `HeadlessChrome`: it follows what is said to that name, or
else to all. It is Claude that looks through it, for somebody who asked: what is said to
`Claude-User`, the name of that, is followed too, and both have to agree. The longest
path that is named wins, and what allows wins over what closes.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import quote

NAME, READER = "headlesschrome", "claude-user"
# In characters: the rest is not read, as the RFC allows.
MOST = 500 * 2**10


@dataclass(frozen=True)
class Rules:
    # Whether each path is open, for each name that is followed.
    paths: tuple[tuple[tuple[str, bool], ...], ...] = ()
    # In seconds, between two pages.
    delay: float = 0

    def allow(self, path: str) -> bool:
        path = _same(path).replace("*", "%2A").replace("$", "%24")
        return all(
            max(
                ((len(one), fine) for one, fine in paths if _is_in(path, one)),
                default=(0, True),
            )[1]
            for paths in self.paths
        )


def read_rules(said: str) -> Rules:
    groups: dict[str, list[tuple[str, str]]] = {}
    # Keep only the groups we use, once each even if a name is repeated.
    names: set[str] = set()
    ended = False
    for name, value in _read_lines(said[:MOST]):
        if name == "user-agent":
            # Several names in a row share what follows.
            if ended:
                names.clear()
                ended = False
            if (agent := value.lower()) in (NAME, READER, "*"):
                names.add(agent)
                groups.setdefault(agent, [])
        elif name in ("allow", "disallow", "crawl-delay"):
            ended = True
            for one in names:
                groups[one].append((name, value))
    ours = [groups.get(NAME, groups.get("*", [])), groups.get(READER, [])]
    return Rules(
        # Without a path, nothing is closed.
        tuple(
            tuple(
                (_pattern(at), what == "allow")
                for what, at in one
                if what != "crawl-delay" and at.startswith(("/", "*"))
            )
            for one in ours
        ),
        max(
            (
                _read_delay(at)
                for one in ours
                for what, at in one
                if what == "crawl-delay"
            ),
            default=0,
        ),
    )


def _read_lines(said: str) -> Iterator[tuple[str, str]]:
    for line in said.removeprefix("\ufeff").splitlines():
        name, colon, value = line.partition("#")[0].partition(":")
        if colon:
            yield name.strip().lower(), value.strip()


def _read_delay(said: str) -> float:
    try:
        delay = float(said)
    except ValueError:
        return 0
    # Not even a number, sometimes.
    return delay if delay > 0 else 0


def _pattern(path: str) -> str:
    """Only the final dollar sign can mean the end of a path."""
    end = "$" if path.endswith("$") else ""
    return _same(path.removesuffix(end)).replace("$", "%24") + end


def _same(path: str) -> str:
    """Only unreserved ASCII can be unescaped (RFC 9309, section 2.2.2).
    In particular, %2A is a literal star, never a wildcard."""

    def normalize(found: re.Match[str]) -> str:
        char = chr(int(found[1], 16))
        if char.isascii() and (char.isalnum() or char in "-._~"):
            return char
        return found[0].upper()

    return re.sub(r"%([0-9a-fA-F]{2})", normalize, quote(path, safe="/%:@!$&'()*+,;=?"))


def _is_in(path: str, named: str) -> bool:
    """`*` is anything, and `$` the end. Without `re`: a site could make it endless."""
    whole = named.endswith("$")
    first, *rest = named.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not whole or at == len(path)
    *middle, last = rest
    for part in middle:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    if whole:
        return path.endswith(last) and len(path) - len(last) >= at
    return path.find(last, at) >= 0
