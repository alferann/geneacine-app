"""The desk of a search, with an invented site: no test goes on the Internet.

    python -I desk_with_site.py FOLDER LINE

`https://demo.invalid/acte.png` is the file `acte.png` of FOLDER.
"""

import sys
from pathlib import Path
from urllib.parse import urlsplit

from geneacine import agents, asking, pieces
from geneacine.desk import Desk, serve
from geneacine.tree import data_folder

KINDS = {".html": "text/html; charset=utf-8"}


def give(folder):
    def fetch(address):
        file = Path(folder, urlsplit(address).path.lstrip("/"))
        if not file.is_file():
            raise TimeoutError
        return address, KINDS.get(file.suffix, "image/png"), file.read_bytes()

    return fetch


def use_site(folder, put=setattr):
    """Have Claude start this desk instead of the one in service."""
    real = agents.desk_of

    def desk_of(data, line):
        args = ["-I", str(Path(__file__).resolve()), str(folder), str(line)]
        return real(data, line) | {"command": sys.executable, "args": args}

    put(asking, "desk_of", desk_of)


if __name__ == "__main__":
    pieces._fetch = give(sys.argv[1])
    desk = Desk(data_folder(), int(sys.argv[2]))
    serve(desk, sys.stdin.buffer, sys.stdout.buffer)
