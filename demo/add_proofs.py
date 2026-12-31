"""Add to the invented family what a Gramps export cannot say: records that somebody
has read, a story, leads that are not in the tree, and portraits.

    uv run --project backend python demo/add_proofs.py FOLDER
"""

import sys
from contextlib import closing
from pathlib import Path

from geneacine.tree import batch, open_tree

# As build_family.py numbers them.
MILLER, WEAVER, NAMESAKE = "I0007", "I0014", "I0288"
# Whose face is where in which picture: its middle and its height, in percent, then the
# size of the picture. The one at the centre has none, nor most of the others.
PORTRAITS = {
    "I0003": ("O0001", 77, 53, 27, (1600, 1100)),
    "I0007": ("O0001", 28, 34, 36, (1600, 1100)),
    "I0008": ("O0001", 53.5, 36, 36, (1600, 1100)),
    "I0005": ("O0006", 41, 50, 34, (1600, 800)),
    "I0006": ("O0006", 54.7, 49, 34, (1600, 800)),
    "I0014": ("O0006", 27.2, 49, 34, (1600, 800)),
    "I0015": ("O0010", 50, 41, 58, (640, 860)),
    "I0016": ("O0000", 50, 40, 58, (900, 1200)),
}


def add_proofs(data: Path) -> None:
    """Only once, however often it runs."""
    with closing(open_tree(data)) as tree:
        if tree.execute("SELECT 1 FROM family WHERE id = 'F9000'").fetchone():
            return
        with batch(tree, "démonstration", "des preuves et des pistes"):
            for kind, proof in (("Birth", "prouve"), ("Death", "recit")):
                tree.execute(
                    "UPDATE event SET proof = ? WHERE type = ? AND id ="
                    " (SELECT event FROM participant JOIN event ON event.id = event"
                    " WHERE person = ? AND type = ? ORDER BY position LIMIT 1)",
                    (proof, kind, MILLER, kind),
                )
            # Somebody has read the judgment.
            tree.execute(
                "UPDATE event SET proof = 'prouve' WHERE type = 'Condamnation'"
            )
            tree.execute(
                "INSERT INTO event (id, type, date, date_min, date_max, description,"
                " proof) VALUES ('E9000', 'Military Service',"
                ' \'{"kind": "exact", "start": "1921"}\', \'1921-01-01\','
                " '1921-12-31', 'Un homonyme de la même classe, né ailleurs',"
                " 'candidat')"
            )
            tree.execute(
                "INSERT INTO participant (event, person, position)"
                " VALUES ('E9000', ?, 9)",
                (MILLER,),
            )
            # Where he may have served, and only he: a place that is itself a lead.
            tree.execute(
                "INSERT INTO place (id, type, label, region, country, latitude,"
                " longitude) VALUES ('P9000', 'Village', 'Rocheguerne, Cantal,"
                " Auvergne, France', 'Auvergne', 'France', 45.12, 2.74)"
            )
            tree.execute("UPDATE event SET place = 'P9000' WHERE id = 'E9000'")
            # A place of which nobody knows exactly where it was, nor by which name.
            (irish,) = tree.execute(
                "SELECT id FROM place WHERE label LIKE 'Ballymorrin%'"
            ).fetchone()
            tree.execute("UPDATE place SET approximate = 1 WHERE id = ?", (irish,))
            tree.execute(
                "INSERT INTO place_name (place, position, value, language, date)"
                " VALUES (?, 1, 'Baile Uí Mhorrín', 'ga',"
                ' \'{"kind": "before", "start": "1850"}\')',
                (irish,),
            )
            # A document that is perhaps about him, and no more.
            tree.execute(
                "INSERT INTO media_link (media, event) VALUES ('O0007', 'E9000')"
            )
            # Somebody of the right name, that no record links to the weaver.
            tree.execute(
                "INSERT INTO family (id, father) VALUES ('F9000', ?)", (NAMESAKE,)
            )
            tree.execute(
                "INSERT INTO child (family, person, father_proof)"
                " VALUES ('F9000', ?, 'candidat')",
                (WEAVER,),
            )


def add_portraits(data: Path) -> None:
    """Only once too: those that were changed since stay."""
    with closing(open_tree(data)) as tree:
        if tree.execute("SELECT 1 FROM media_link WHERE portrait").fetchone():
            return
        with batch(tree, "démonstration", "des portraits"):
            for person, (media, x, y, height, size) in PORTRAITS.items():
                half = height / 2, height / 2 * size[1] / size[0]
                tree.execute(
                    "INSERT INTO media_link (media, person, x1, y1, x2, y2, portrait,"
                    " position) VALUES (?, ?, ?, ?, ?, ?, 1, 9)",
                    (media, person, x - half[1], y - half[0], x + half[1], y + half[0]),
                )


if __name__ == "__main__":
    add_proofs(Path(sys.argv[1]))
    add_portraits(Path(sys.argv[1]))
