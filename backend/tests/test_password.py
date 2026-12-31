import os
import sqlite3
import subprocess
import sys
from contextlib import closing, suppress
from getpass import GetPassWarning

import pytest
from argon2 import extract_parameters
from argon2.exceptions import InvalidHashError
from argon2.low_level import Type

from geneacine import password
from geneacine.cli import main

GOOD = "douze signes au moins"


@pytest.fixture
def typed(monkeypatch):
    """What the user types, one line for each question."""
    lines = []

    def answer(question):
        line = lines.pop(0)
        if isinstance(line, BaseException):
            raise line
        return line

    monkeypatch.setattr(password, "getpass", answer)
    return lines


def kept(data):
    if not (data / "application.sqlite").exists():
        return None
    with closing(sqlite3.connect(data / "application.sqlite")) as base:
        return base.execute("SELECT hash FROM password").fetchone()[0]


def test_the_command_keeps_a_strong_hash_and_shows_nothing(typed, data, capsys):
    typed += [GOOD, GOOD]
    assert main(["mot-de-passe"]) == 0
    said = capsys.readouterr()
    assert GOOD not in said.out + said.err
    used = extract_parameters(kept(data))
    assert used.type is Type.ID
    # The least that OWASP asks for.
    assert used.memory_cost >= 19 * 1024 and used.time_cost >= 2
    assert password.is_right(GOOD, kept(data))
    assert not password.is_right("autre chose", kept(data))


def test_a_real_terminal_does_not_show_what_is_typed(data):
    ours, theirs = os.openpty()
    run = "from geneacine.cli import main; raise SystemExit(main(['mot-de-passe']))"
    command = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", run],
        stdin=theirs,
        stdout=theirs,
        stderr=theirs,
        start_new_session=True,  # not the terminal of whoever runs the tests
    )
    os.close(theirs)
    shown = b""
    try:
        for question in (b"plus) : ", b"fois : "):
            while not shown.endswith(question):
                shown += os.read(ours, 1024)
            os.write(ours, GOOD.encode() + b"\n")
        # Linux says that the command left its terminal with an error.
        with suppress(OSError):
            while more := os.read(ours, 1024):
                shown += more
        assert command.wait(20) == 0
    finally:
        command.kill()
        command.wait()
        os.close(ours)
    assert "C'est fait" in shown.decode()
    assert GOOD.encode() not in shown
    assert password.is_right(GOOD, kept(data))


def test_the_command_replaces_the_password(typed, data):
    typed += [GOOD, GOOD, GOOD + " 2", GOOD + " 2"]
    assert main(["mot-de-passe"]) == main(["mot-de-passe"]) == 0
    assert not password.is_right(GOOD, kept(data))
    assert password.is_right(GOOD + " 2", kept(data))


@pytest.mark.parametrize(
    ("lines", "status"),
    [
        ([GOOD, GOOD + "!"], 1),
        (["onze signes"] * 2, 1),
        (["é" * 600] * 2, 1),
        ([GetPassWarning()], 1),
        ([EOFError()], 1),
        ([UnicodeDecodeError("utf-8", b"\xff", 0, 1, "?")], 1),
        ([GOOD, KeyboardInterrupt()], 130),
    ],
)
def test_a_refused_password_changes_nothing(typed, data, capsys, lines, status):
    typed += lines
    assert main(["mot-de-passe"]) == status
    assert "Rien n'a changé" in capsys.readouterr().err
    assert kept(data) is None


def test_the_password_is_never_an_argument(data, capsys):
    with pytest.raises(SystemExit):
        main(["mot-de-passe", GOOD])
    assert kept(data) is None


def test_a_hash_that_cannot_be_read_is_not_a_wrong_password():
    with pytest.raises(InvalidHashError):
        password.is_right(GOOD, "not a hash")


def test_a_broken_database_is_said_with_what_to_do(typed, data, capsys):
    data.mkdir(exist_ok=True)
    (data / "application.sqlite").write_bytes(b"not a database" * 100)
    typed += [GOOD, GOOD]
    assert main(["mot-de-passe"]) == 1
    said = capsys.readouterr().err
    assert "renommez-le sans l'effacer" in said and "vos réponses" in said
