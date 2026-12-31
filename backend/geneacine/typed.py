"""What the user types in a form, as strict and as short as what the searches write."""

from fastapi import HTTPException

from .ancestry import LONGEST
from .proposal import Bad, read_text

# Each part of a name, how the user calls it, and its longest, as for the searches.
NAME = {
    "given": ("Prénoms", 100),
    "call": ("Prénom usuel", 100),
    "prefix": ("Particule", LONGEST),
    "surname": ("Nom", 100),
}
NAMELESS = "Un prénom ou un nom est attendu."


def say(error: Bad) -> str:
    said = str(error)
    return f"{said[:1].upper()}{said[1:]}."


def read_said(what: str, said: str, most: int) -> str:
    """It can be empty."""
    try:
        return read_text(said, most) if said.strip() else ""
    except Bad as error:
        raise HTTPException(422, f"{what} : {error}.") from None


def one_line(what: str, said: str, most: int) -> str:
    return " ".join(read_said(what, said, most).split())
