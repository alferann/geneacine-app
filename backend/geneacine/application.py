"""The database of the application: what it needs to remember, apart from the tree."""

import sqlite3
from pathlib import Path

from .tree import closed_file

# Run at each opening, so that a table added later reaches the bases already made.
SCHEMA = """
CREATE TABLE IF NOT EXISTS password (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    hash TEXT NOT NULL
) STRICT;

-- A browser that gave the password once. It stays known when it is signed out:
-- the wrong passwords of the others do not slow it down.
CREATE TABLE IF NOT EXISTS browser (
    id INTEGER PRIMARY KEY,
    fingerprint BLOB NOT NULL UNIQUE,  -- SHA-256 of its token, which is not kept
    open_until INTEGER NOT NULL        -- in Unix time; 0 when it is signed out
) STRICT;

-- How the user turned a document to read it, clockwise. Not in the tree: it says
-- nothing of the family, and each write there keeps a copy of the whole tree.
CREATE TABLE IF NOT EXISTS turned (
    media TEXT PRIMARY KEY,
    degrees INTEGER NOT NULL CHECK (degrees IN (90, 180, 270))
) STRICT;

-- What a document is when the user said it. The tree has no place for it. Without a
-- line, gallery.py works it out from the title and the links.
CREATE TABLE IF NOT EXISTS kind (
    media TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('acte', 'photo', 'lieu', 'autre'))
) STRICT;

-- Each time the user said "Vu": the last batch of the tree, search and task that the
-- sheet showed. The next sheet starts from there. See news.py.
CREATE TABLE IF NOT EXISTS sheet (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seen_at TEXT NOT NULL,
    batch INTEGER NOT NULL,
    made_at TEXT NOT NULL,  -- of this batch: another date means another tree
    searched INTEGER NOT NULL,
    waiting INTEGER NOT NULL,
    counts TEXT NOT NULL CHECK (json_valid(counts))
) STRICT;

-- Where a search looked, most often to find nothing. A site that did not answer is
-- not that.
CREATE TABLE IF NOT EXISTS searched (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    session TEXT NOT NULL,  -- as `who` in the batches of the tree
    person TEXT,
    place TEXT NOT NULL,  -- a site, a register
    sought TEXT NOT NULL,
    answered INTEGER NOT NULL CHECK (answered IN (0, 1)),
    kind TEXT,  -- of act, a word of kinds.py; NULL when the search did not say it
    -- 1 when it did find one: the tree does not always have a fact to say so.
    found INTEGER NOT NULL DEFAULT 0 CHECK (found IN (0, 1))
) STRICT;

-- What a search cannot do without the user.
CREATE TABLE IF NOT EXISTS waiting (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    session TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('acte', 'fusion', 'paiement', 'question')),
    person TEXT,
    said TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    done_at TEXT
) STRICT;

-- The queue of what to look for, each line with all that its search needs to go on
-- after it was stopped. See research.py.
CREATE TABLE IF NOT EXISTS research (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    place INTEGER NOT NULL,  -- in the queue: the lowest goes first
    question TEXT NOT NULL,  -- empty: all that is missing about this person
    person TEXT,
    -- The other end of a doubtful link, only to check that it can leave.
    other TEXT,
    proposed_by INTEGER,  -- the line whose search proposed it; NULL for the user
    state TEXT NOT NULL DEFAULT 'a_faire' CHECK (
        state IN ('a_faire', 'en_cours', 'a_relire', 'attend', 'finie', 'de_cote')
    ),
    started_at TEXT,  -- the last time: what it took on the sites since is of this start
    session TEXT UNIQUE,  -- `search_name()` of its first start, kept from then on
    asks INTEGER,  -- the line of `waiting` whose answer it needs
    failures INTEGER NOT NULL DEFAULT 0,  -- in a row
    -- Exactly as they were given: written again, the same lot is known by its text.
    proposal TEXT,  -- of the one who searched
    review TEXT,  -- of the one who read again
    lot TEXT,  -- what goes in the tree once both are compared
    report TEXT NOT NULL DEFAULT '',  -- for the user: what came of it, or why not
    before TEXT NOT NULL DEFAULT '',  -- its reports before "Reprendre", the last first
    ended_at TEXT,
    of_climb INTEGER NOT NULL DEFAULT 0 CHECK (of_climb IN (0, 1)),
    -- 1 when it comes from the old folder: it never leaves with the name of somebody
    -- presumed alive, whom the user did not choose to search.
    strict INTEGER NOT NULL DEFAULT 0 CHECK (strict IN (0, 1)),
    CHECK (state <> 'attend' OR asks IS NOT NULL)
) STRICT;

-- "Remonter depuis cette personne": one at most. Who comes next is not kept, it is
-- worked out from the tree each time. See climbing.py.
CREATE TABLE IF NOT EXISTS climb (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    person TEXT NOT NULL,
    started_at TEXT NOT NULL,
    running INTEGER NOT NULL CHECK (running IN (0, 1))
) STRICT;

-- Those that the user told this climb to leave aside.
CREATE TABLE IF NOT EXISTS passed (
    person TEXT PRIMARY KEY
) STRICT;

-- What the user tells all the searches, in their own words. See research.py.
CREATE TABLE IF NOT EXISTS instructions (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    said TEXT NOT NULL,
    -- 0 once it named somebody confidential when a search was to leave with it, or
    -- somebody presumed alive before the searches could be about them. It stays so,
    -- whoever is in the tree later, until the user writes it again.
    told INTEGER NOT NULL DEFAULT 1 CHECK (told IN (0, 1))
) STRICT;

-- The digest of each original taken from the folder of the old searches, when it was
-- copied: it tells a damaged copy from an original that changed. See taking_over.py.
CREATE TABLE IF NOT EXISTS original (
    -- A name on the disk is not always text.
    path BLOB NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY (path, digest)
) STRICT;

-- What a search took on a site, one line for each page that was looked at. Its file is
-- beside the tree, under the sum of what the site gave: see pieces.py.
CREATE TABLE IF NOT EXISTS piece (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    research INTEGER NOT NULL,
    taken_at TEXT NOT NULL,
    address TEXT NOT NULL,  -- where it really was, after the redirections
    path TEXT NOT NULL,
    page INTEGER NOT NULL,  -- of a PDF or a TIFF, from 1
    -- Of the file, when the browser took it on the page at `address`: often on another
    -- site, and only good for a few minutes.
    given_by TEXT,
    UNIQUE (research, path, page)
) STRICT;

-- Each time that a model was called. The limit of a night counts those of Claude, and
-- the one that has no end yet is the one that works now: see working.py.
CREATE TABLE IF NOT EXISTS call (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    research INTEGER NOT NULL,
    model TEXT NOT NULL CHECK (model IN ('claude', 'codex')),
    made_at TEXT NOT NULL,
    how TEXT  -- as agents.End, or 'cut' when this program was stopped before it
) STRICT;

-- A model that cannot be called before a while. No line of the queue is to blame.
CREATE TABLE IF NOT EXISTS resting (
    model TEXT PRIMARY KEY CHECK (model IN ('claude', 'codex')),
    until TEXT NOT NULL,
    why TEXT NOT NULL CHECK (why IN ('quota', 'absent'))
) STRICT;

-- What a model reads on a document, one line for each page, and for each part that the
-- user asked for. Not in the tree: it proves nothing, and no search is given it. See
-- deciphering.py.
CREATE TABLE IF NOT EXISTS reading (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    media TEXT NOT NULL,
    digest TEXT NOT NULL,  -- SHA-256 of its file, when it was asked for
    page INTEGER NOT NULL,
    -- The part, in percent of the upright image, before the user turned it.
    x1 REAL NOT NULL,
    y1 REAL NOT NULL,
    x2 REAL NOT NULL,
    y2 REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'attend' CHECK (
        state IN ('attend', 'en_cours', 'lue', 'de_cote')
    ),
    failures INTEGER NOT NULL DEFAULT 0,  -- in a row
    why TEXT NOT NULL DEFAULT '',  -- for the user: the last failure, or the refusal
    read_at TEXT,
    said TEXT CHECK (json_valid(said)),  -- as deciphering.keep() writes it
    -- 1 when nobody asked for it: those of the user go first.
    automatic INTEGER NOT NULL DEFAULT 0 CHECK (automatic IN (0, 1)),
    model TEXT,  -- who read it, or tried last
    found TEXT CHECK (found IN ('lue', 'vide', 'illisible', 'incomplete')),
    missing TEXT NOT NULL DEFAULT '',  -- of an incomplete one: what is not there
    -- Of a page too dense to be read at once: what was read of it so far, part by part.
    -- See cutting.py.
    parts TEXT CHECK (json_valid(parts)),
    -- 1 once the user removed that of a page: it does not come back by itself.
    removed INTEGER NOT NULL DEFAULT 0 CHECK (removed IN (0, 1)),
    CHECK ((state = 'lue') = (said IS NOT NULL))
) STRICT;
CREATE INDEX IF NOT EXISTS reading_media ON reading (media);

-- What the user wrote in place of the title and of the summary that a model gave to a
-- document. Apart from the readings: none of them replaces it. See captions.py.
CREATE TABLE IF NOT EXISTS caption (
    media TEXT PRIMARY KEY,
    title TEXT,  -- NULL: still that of the reading; empty: none
    summary TEXT,
    digest TEXT NOT NULL,  -- of its file then; empty when it could not be opened
    CHECK (title IS NOT NULL OR summary IS NOT NULL)
) STRICT;

-- A detail that the user cut out of a document: only its frame. See clippings.py.
CREATE TABLE IF NOT EXISTS clipping (
    -- Never given again: it is in the addresses of the pages.
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at TEXT NOT NULL,
    media TEXT NOT NULL,
    digest TEXT NOT NULL,  -- of its file then
    page INTEGER NOT NULL,
    -- In percent of the upright image, before the user turned it.
    x1 REAL NOT NULL,
    y1 REAL NOT NULL,
    x2 REAL NOT NULL,
    y2 REAL NOT NULL,
    title TEXT NOT NULL  -- empty when the user gave none
) STRICT;
CREATE INDEX IF NOT EXISTS clipping_media ON clipping (media);

-- The documents on which words that are gone named somebody confidential: without those
-- words, nothing else would say that they must not leave. See deciphering.hold().
CREATE TABLE IF NOT EXISTS held (media TEXT PRIMARY KEY) STRICT;

-- Whether the pages are read without being asked, and when the last one was. Without a
-- line, they are: see next_page.py.
CREATE TABLE IF NOT EXISTS steady (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    running INTEGER NOT NULL DEFAULT 1 CHECK (running IN (0, 1)),
    last_at TEXT
) STRICT;

-- What was found in the file of a document, not to open it again until it changes.
CREATE TABLE IF NOT EXISTS opened (
    path TEXT PRIMARY KEY,
    version TEXT NOT NULL,  -- its size and its date
    digest TEXT NOT NULL,
    pages INTEGER NOT NULL  -- 0 when it cannot be shown
) STRICT;

-- The remarkable facts that the user keeps, or does not want to see. Only which ones:
-- what they say is worked out from the tree each time. See fun_facts.py.
CREATE TABLE IF NOT EXISTS fun_fact (
    kind TEXT NOT NULL,
    person TEXT NOT NULL,
    -- Another person, an event or a place in a document, when several are of this kind.
    other TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('gardee', 'cachee')),
    PRIMARY KEY (kind, person, other)
) STRICT;

-- What a model said of the events of the tree, by their sort and their description
-- only: the tree does not have it. Without a verdict, it was asked in vain. See
-- sorting.py.
CREATE TABLE IF NOT EXISTS sorted (
    kind TEXT NOT NULL,
    said TEXT NOT NULL,
    verdict TEXT CHECK (verdict IN ('grave', 'marquant', 'courant')),
    failures INTEGER NOT NULL DEFAULT 0,  -- in a row
    tried_at TEXT,  -- the last failure, or the call that has no end yet
    -- Said to be common among others when its words are grave: to be asked alone.
    doubted INTEGER NOT NULL DEFAULT 0 CHECK (doubted IN (0, 1)),
    PRIMARY KEY (kind, said)
) STRICT;

-- Somebody known whom a search tied to the family by a path that goes out of the tree:
-- a lead, as deciding.py leaves it. See kinship.py.
CREATE TABLE IF NOT EXISTS kinship (
    research INTEGER PRIMARY KEY,
    made_at TEXT NOT NULL,
    said TEXT NOT NULL CHECK (json_valid(said))
) STRICT;

-- When the searches may run. Without a line, they do not: see research.py.
CREATE TABLE IF NOT EXISTS pace (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    running INTEGER NOT NULL CHECK (running IN (0, 1)),
    -- Hours of the user, in Paris: the server can be on another time.
    start_hour INTEGER NOT NULL CHECK (start_hour BETWEEN 0 AND 23),
    end_hour INTEGER NOT NULL CHECK (end_hour BETWEEN 0 AND 23),
    most INTEGER NOT NULL CHECK (most BETWEEN 1 AND 10),  -- questions in a night
    CHECK (end_hour <> start_hour)
) STRICT;
"""
# Added to these tables since they were first made: the older bases get them too.
ADDED = {
    "waiting": {
        # What the user said to a question, which is not "C'est réglé"; empty when they
        # do not know.
        "answer": "TEXT",
        # Whether the user was told that the searches would have this answer. Otherwise
        # they never do, whoever is in the tree later.
        "told": "INTEGER NOT NULL DEFAULT 0 CHECK (told IN (0, 1))",
        "not_before": "TEXT",  # "Plus tard": when to ask again
        # What stopped the browser: the site refused it, or gives its image in pieces.
        "why": "TEXT NOT NULL DEFAULT '' CHECK (why IN ('', 'refus', 'morceaux'))",
    },
    "research": {
        "other": "TEXT",
        "before": "TEXT NOT NULL DEFAULT ''",
        "of_climb": "INTEGER NOT NULL DEFAULT 0 CHECK (of_climb IN (0, 1))",
        "strict": "INTEGER NOT NULL DEFAULT 0 CHECK (strict IN (0, 1))",
    },
    "searched": {
        "kind": "TEXT",
        "found": "INTEGER NOT NULL DEFAULT 0 CHECK (found IN (0, 1))",
    },
    "reading": {
        "automatic": "INTEGER NOT NULL DEFAULT 0 CHECK (automatic IN (0, 1))",
        "model": "TEXT",
        "found": "TEXT CHECK (found IN ('lue', 'vide', 'illisible', 'incomplete'))",
        "missing": "TEXT NOT NULL DEFAULT ''",
        "parts": "TEXT CHECK (json_valid(parts))",
        "removed": "INTEGER NOT NULL DEFAULT 0 CHECK (removed IN (0, 1))",
    },
    "piece": {"given_by": "TEXT"},
}
# How the report of a question taken over from the old folder starts.
TAKEN_OVER = "Reprise de l’ancien dossier"
# What a new column says of the lines that were there before it.
FILLED = {
    ("research", "strict"): "UPDATE research SET strict = 1"  # noqa: S608
    f" WHERE instr(report || before, '{TAKEN_OVER}')",
    # Refused by the rules that kept the living and the last 110 years: they are lifted.
    # What is confidential is looked at again before anything leaves.
    ("reading", "automatic"): "UPDATE reading SET state = 'attend', why = ''"
    " WHERE state = 'de_cote' AND (instr(why, 'présumée vivante')"
    " OR instr(why, 'moins de 110 ans') OR instr(why, 'Avant votre correction') = 1)",
    ("reading", "model"): "UPDATE reading SET model = 'codex' WHERE state = 'lue'",
    ("reading", "found"): "UPDATE reading SET found ="
    " iif(json_array_length(said, '$.acts'), 'lue', 'illisible') WHERE state = 'lue'",
}
# The numbers of the tree that it cites, by table. An older tree can have taken the
# place of the one that gave them: given again, what is said would be about another.
CITED = {
    "person": "SELECT person FROM searched UNION SELECT person FROM waiting"
    " UNION SELECT person FROM research UNION SELECT other FROM research"
    " UNION SELECT person FROM climb UNION SELECT person FROM passed"
    " UNION SELECT person FROM fun_fact UNION SELECT other FROM fun_fact"
    " UNION SELECT said ->> 'from' FROM kinship",
    "event": "SELECT other FROM fun_fact",
    "media": "SELECT media FROM turned UNION SELECT media FROM reading"
    " UNION SELECT media FROM kind UNION SELECT media FROM caption"
    " UNION SELECT media FROM clipping UNION SELECT media FROM held"
    # As attributing.py writes it: where in the document, then which one.
    " UNION SELECT substr(other, instr(other, ':') + 1) FROM fun_fact"
    " WHERE kind IN ('acte', 'curiosite')",
}


# Created after `_missing()` adds new columns to older bases.
INDEXES = """
CREATE INDEX IF NOT EXISTS reading_pages ON reading (
    id, media, digest, page, state, found, removed, why
) WHERE x1 < 1 AND y1 < 1 AND x2 > 99 AND y2 > 99;
CREATE INDEX IF NOT EXISTS reading_state ON reading (
    state, automatic, failures, id, media, digest
);
"""


def open_application(data: Path) -> sqlite3.Connection:
    base = sqlite3.connect(closed_file(data, "application.sqlite"), autocommit=True)
    base.executescript(SCHEMA)
    if _missing(base):
        base.execute("BEGIN IMMEDIATE")
        # Another process may have added them while this one was waiting.
        for change in _missing(base):
            base.execute(change)
        base.execute("COMMIT")
    base.executescript(INDEXES)
    return base


def attach_application(tree: sqlite3.Connection, data: Path) -> None:
    """Keep the queue and the tree in one SQLite transaction, even on a sudden stop."""
    open_application(data).close()
    tree.execute("ATTACH ? AS application", (str(data / "application.sqlite"),))


def _missing(base: sqlite3.Connection) -> list[str]:
    return [
        change
        for table, columns in ADDED.items()
        for name, kind in columns.items()
        if name not in {row[1] for row in base.execute(f"PRAGMA table_info({table})")}
        for change in (
            f"ALTER TABLE {table} ADD COLUMN {name} {kind}",
            FILLED.get((table, name)),
        )
        if change
    ]
