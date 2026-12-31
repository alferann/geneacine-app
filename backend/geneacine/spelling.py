"""The same name, however it was written: accents, addresses, web pages, file names.

Shared by what keeps the family out of the repository and the living out of what a
search reads. Only the standard library: check_private.py runs before each commit.
"""

import html
import re
import unicodedata

# What JSON, a URL and a web page write for a letter.
ESCAPED = re.compile(
    r"[\\%]u[0-9a-fA-F]{4}|(?:%[0-9a-fA-F]{2})+"
    r"|&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z][a-zA-Z0-9]{1,31});?"
)
# Neither accents nor formats for Unicode, and yet nothing shows.
INVISIBLE = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0"
    "\U000e0100-\U000e01ef]"
)
# Those that Unicode does not take apart, as in search.ts.
_APART = {"œ": "oe", "æ": "ae", "ø": "o", "đ": "d", "ð": "d", "ł": "l", "þ": "th"}
LETTERS = str.maketrans(
    _APART
    | {letter.upper(): said.upper() for letter, said in _APART.items()}
    | {"ı": "i", "ß": "ss", "ẞ": "SS"}
)


def bare(text: str) -> str:
    """Without accents, nor the invisible characters that would cut a word."""
    if text.isascii():
        return text
    letters = unicodedata.normalize("NFKD", text).translate(LETTERS)
    shown = (c for c in letters if unicodedata.category(c) not in ("Mn", "Cf"))
    return INVISIBLE.sub("", "".join(shown))


def fold(text: str) -> str:
    """Without case nor accents. Lines stay the same."""
    return bare(text).casefold()


def readings(text: str) -> list[str]:
    """The text, and before it, when they differ, what it says once decoded."""
    decoded = text
    for _ in range(3):  # "%25C3%25A9" was encoded twice
        decoded = ESCAPED.sub(_decoded, decoded)
    # Both: "50%41Valombre" must not become a single word that nobody looks for.
    return [text] if decoded == text else [decoded, text]


def _decoded(found: re.Match) -> str:
    code = found[0]
    if code.startswith("&"):
        letters = html.unescape(code)
    elif code[1] == "u":
        letters = chr(int(code[2:], 16))
    else:
        letters = decode(bytes.fromhex(code.replace("%", "")))
    return letters.replace("\n", " ")  # lines stay the same


def decode(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")
