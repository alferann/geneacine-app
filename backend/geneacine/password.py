"""The only password of the application. Only its Argon2id hash is kept."""

import signal
import sqlite3
import sys
import unicodedata
import warnings
from contextlib import closing
from getpass import GetPassWarning, getpass
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .application import open_application

SHORTEST = 12
LONGEST = 1024  # in bytes
# 64 MB of memory each time: see Door for how many run at once.
HASHER = PasswordHasher()


def choose_password(data: Path) -> int:
    """The command that sets or replaces it. Never shown, nor given as an argument."""
    print(f"Mot de passe de l'application rangée dans {data}")
    try:
        with warnings.catch_warnings():
            # Without a terminal, getpass would show what is typed.
            warnings.simplefilter("error", GetPassWarning)
            password = getpass(f"Nouveau mot de passe ({SHORTEST} signes ou plus) : ")
            again = getpass("Encore une fois : ")
    except KeyboardInterrupt:
        print("\nInterrompu. Rien n'a changé.", file=sys.stderr)
        return 128 + signal.SIGINT
    except (EOFError, GetPassWarning):
        return _refuse("il se tape dans un terminal")
    except UnicodeDecodeError:
        return _refuse("le terminal n'écrit pas en UTF-8")
    if password != again:
        return _refuse("les deux ne sont pas pareils")
    if len(password) < SHORTEST:
        return _refuse(f"il faut {SHORTEST} signes ou plus")
    if len(password.encode()) > LONGEST:
        return _refuse("il est trop long")
    try:
        set_password(data, password)
    except sqlite3.DatabaseError as error:
        if error.sqlite_errorname not in ("SQLITE_NOTADB", "SQLITE_CORRUPT"):
            return _refuse(error)
        return _refuse(
            "application.sqlite est abîmé. L'arbre n'y est pas, mais il garde aussi"
            " la file des recherches, vos réponses et vos consignes : renommez-le sans"
            " l'effacer, « sqlite3 FICHIER .recover » peut en retrouver une partie."
            " Relancez ensuite cette commande"
        )
    except (OSError, sqlite3.Error) as error:
        return _refuse(error)
    print("C'est fait. Tous les appareils sont déconnectés.")
    return 0


def _refuse(why: object) -> int:
    print(f"Mot de passe refusé : {why}. Rien n'a changé.", file=sys.stderr)
    return 1


def set_password(data: Path, password: str) -> None:
    """Every session ends with the old one."""
    new = HASHER.hash(_same_everywhere(password))
    with closing(open_application(data)) as base:
        base.execute("BEGIN IMMEDIATE")
        base.execute("INSERT OR REPLACE INTO password VALUES (1, ?)", (new,))
        base.execute("UPDATE browser SET open_until = 0")
        base.execute("COMMIT")


def is_right(password: str, expected: str) -> bool:
    try:
        return HASHER.verify(expected, _same_everywhere(password))
    except VerifyMismatchError:
        return False


def _same_everywhere(password: str) -> str:
    # Two keyboards can write the same accent in two ways.
    return unicodedata.normalize("NFKC", password)
