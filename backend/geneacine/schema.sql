-- The tree. Every write goes through tree.batch(), which logs it in `change`.
--
-- id       the identifier shown to the user, kept from Gramps (I0001, F0001...).
-- handle   Gramps' own key: it recognises the same record in a later import.
-- extra    JSON, what an import found and had no column for, kept as it was:
--            attributes, text and children, each child with its tag.
-- attributes  JSON, a list of {"type", "value"}.
-- private  marked confidential by the user: never exported nor sent to an AI. The
--          arbre.ged beside the database does have it: it is a copy of the tree.
-- type     kept as Gramps writes it (Birth, Baptism, Married Name...); the
--          interface translates.
-- position the order chosen by the user; the first name is the usual one.
--
-- date     JSON, the date as it was recorded, in its own calendar:
--            kind      exact, about, before, after, between, span, from, to, text
--            start     YYYY, YYYY-MM or YYYY-MM-DD; stop for between and span
--            calendar  absent when Gregorian: julian, republican...
--            quality   estimated or calculated, when it is one
--            newyear   the day the year began, when not 1 January (Mar25...)
--            dualdated true when written with both years, as 1744/5; the start
--                      then holds the second one
--            text      what was written, when it is not a date
-- date_min, date_max  the Gregorian days (YYYY-MM-DD) it can fall between,
--          to sort and filter; NULL when open on that side. See dates.py.

CREATE TABLE person (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  sex TEXT NOT NULL DEFAULT 'U' CHECK (sex IN ('F', 'M', 'X', 'U')),
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE name (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  person TEXT NOT NULL REFERENCES person,
  position INTEGER NOT NULL DEFAULT 0,
  type TEXT NOT NULL DEFAULT 'Birth Name',
  given TEXT NOT NULL DEFAULT '',
  call TEXT NOT NULL DEFAULT '',
  prefix TEXT NOT NULL DEFAULT '',
  -- All of them when there are several, as they are read, without the prefix.
  surname TEXT NOT NULL DEFAULT '',
  suffix TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  nick TEXT NOT NULL DEFAULT '',
  date TEXT CHECK (json_valid(date)),
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE family (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  type TEXT NOT NULL DEFAULT 'Unknown',
  father TEXT REFERENCES person,
  mother TEXT REFERENCES person,
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

-- One proof per parent: a record can name the mother and not the father. `connu` is
-- what the user knows without a record; nobody else may say it.
CREATE TABLE child (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  family TEXT NOT NULL REFERENCES family,
  person TEXT NOT NULL REFERENCES person,
  position INTEGER NOT NULL DEFAULT 0,
  father_relation TEXT NOT NULL DEFAULT 'Birth',
  mother_relation TEXT NOT NULL DEFAULT 'Birth',
  father_proof TEXT NOT NULL DEFAULT 'sans_source' CHECK (
    father_proof IN
    ('prouve', 'connu', 'probable', 'candidat', 'recit', 'sans_source')),
  mother_proof TEXT NOT NULL DEFAULT 'sans_source' CHECK (
    mother_proof IN
    ('prouve', 'connu', 'probable', 'candidat', 'recit', 'sans_source')),
  UNIQUE (family, person)
) STRICT;

CREATE TABLE place (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  type TEXT NOT NULL DEFAULT 'Unknown',
  label TEXT NOT NULL,
  region TEXT,
  country TEXT,
  latitude REAL CHECK (latitude BETWEEN -90 AND 90),
  longitude REAL CHECK (longitude BETWEEN -180 AND 180),
  approximate INTEGER NOT NULL DEFAULT 0,
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra)),
  CHECK ((latitude IS NULL) = (longitude IS NULL))
) STRICT;

CREATE TABLE place_name (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  place TEXT NOT NULL REFERENCES place,
  position INTEGER NOT NULL DEFAULT 0,
  value TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT '',
  date TEXT CHECK (json_valid(date))
) STRICT;

CREATE TABLE event (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  type TEXT NOT NULL,
  date TEXT CHECK (json_valid(date)),
  date_min TEXT,
  date_max TEXT,
  place TEXT REFERENCES place,
  description TEXT NOT NULL DEFAULT '',
  proof TEXT NOT NULL DEFAULT 'sans_source' CHECK (
    proof IN ('prouve', 'probable', 'candidat', 'recit', 'sans_source')),
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE participant (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event TEXT NOT NULL REFERENCES event,
  person TEXT REFERENCES person,
  family TEXT REFERENCES family,
  role TEXT NOT NULL DEFAULT 'Primary',
  position INTEGER NOT NULL DEFAULT 0,
  CHECK ((person IS NULL) <> (family IS NULL))
) STRICT;

CREATE TABLE repository (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  type TEXT NOT NULL DEFAULT 'Unknown',
  name TEXT NOT NULL,
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE source (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  title TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL DEFAULT '',
  publication TEXT NOT NULL DEFAULT '',
  abbreviation TEXT NOT NULL DEFAULT '',
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE source_repository (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL REFERENCES source,
  repository TEXT NOT NULL REFERENCES repository,
  position INTEGER NOT NULL DEFAULT 0,
  call_number TEXT NOT NULL DEFAULT '',
  medium TEXT NOT NULL DEFAULT ''
) STRICT;

CREATE TABLE citation (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  source TEXT NOT NULL REFERENCES source,
  page TEXT NOT NULL DEFAULT '',
  confidence INTEGER NOT NULL DEFAULT 2 CHECK (confidence BETWEEN 0 AND 4),
  date TEXT CHECK (json_valid(date)),
  date_min TEXT,
  date_max TEXT,
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE media (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  -- As the import gave it: check it stays in the documents folder to open it.
  path TEXT NOT NULL,
  mime TEXT NOT NULL DEFAULT '',
  checksum TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  date TEXT CHECK (json_valid(date)),
  date_min TEXT,
  date_max TEXT,
  attributes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(attributes)),
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

CREATE TABLE note (
  id TEXT PRIMARY KEY,
  handle TEXT UNIQUE,
  type TEXT NOT NULL DEFAULT 'General',
  text TEXT NOT NULL,
  -- 1 when spaces and line breaks were laid out by hand.
  preformatted INTEGER NOT NULL DEFAULT 0,
  private INTEGER NOT NULL DEFAULT 0,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

-- What a citation, a note or a document is attached to: exactly one owner.
CREATE TABLE citation_link (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  citation TEXT NOT NULL REFERENCES citation,
  position INTEGER NOT NULL DEFAULT 0,
  person TEXT REFERENCES person,
  name INTEGER REFERENCES name,
  family TEXT REFERENCES family,
  child INTEGER REFERENCES child,
  event TEXT REFERENCES event,
  place TEXT REFERENCES place,
  media TEXT REFERENCES media,
  CHECK ((person IS NOT NULL) + (name IS NOT NULL) + (family IS NOT NULL)
    + (child IS NOT NULL) + (event IS NOT NULL) + (place IS NOT NULL)
    + (media IS NOT NULL) = 1)
) STRICT;

CREATE TABLE note_link (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  note TEXT NOT NULL REFERENCES note,
  position INTEGER NOT NULL DEFAULT 0,
  person TEXT REFERENCES person,
  name INTEGER REFERENCES name,
  family TEXT REFERENCES family,
  child INTEGER REFERENCES child,
  event TEXT REFERENCES event,
  place TEXT REFERENCES place,
  repository TEXT REFERENCES repository,
  source TEXT REFERENCES source,
  citation TEXT REFERENCES citation,
  media TEXT REFERENCES media,
  CHECK ((person IS NOT NULL) + (name IS NOT NULL) + (family IS NOT NULL)
    + (child IS NOT NULL) + (event IS NOT NULL) + (place IS NOT NULL)
    + (repository IS NOT NULL) + (source IS NOT NULL) + (citation IS NOT NULL)
    + (media IS NOT NULL) = 1)
) STRICT;

CREATE TABLE media_link (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  media TEXT NOT NULL REFERENCES media,
  position INTEGER NOT NULL DEFAULT 0,
  person TEXT REFERENCES person,
  family TEXT REFERENCES family,
  event TEXT REFERENCES event,
  place TEXT REFERENCES place,
  source TEXT REFERENCES source,
  citation TEXT REFERENCES citation,
  -- The part of the picture that shows the owner, in percent from the top left.
  x1 REAL, y1 REAL, x2 REAL, y2 REAL,
  portrait INTEGER NOT NULL DEFAULT 0,
  CHECK ((person IS NOT NULL) + (family IS NOT NULL) + (event IS NOT NULL)
    + (place IS NOT NULL) + (source IS NOT NULL) + (citation IS NOT NULL) = 1),
  CHECK (portrait = 0 OR person IS NOT NULL),
  CHECK ((x1 IS NULL) + (y1 IS NULL) + (x2 IS NULL) + (y2 IS NULL) IN (0, 4)),
  CHECK (0 <= x1 AND x1 < x2 AND x2 <= 100),
  CHECK (0 <= y1 AND y1 < y2 AND y2 <= 100)
) STRICT;
CREATE UNIQUE INDEX one_portrait ON media_link (person) WHERE portrait = 1;

-- A single row: the person at the centre, and what belongs to no record.
CREATE TABLE tree (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  root TEXT REFERENCES person,
  extra TEXT CHECK (json_valid(extra))
) STRICT;

-- Who wrote, when and why, and each row before and after.
CREATE TABLE batch (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  made_at TEXT NOT NULL,
  who TEXT NOT NULL CHECK (who <> ''),
  why TEXT NOT NULL CHECK (why <> '')
) STRICT;

CREATE TABLE change (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch INTEGER NOT NULL REFERENCES batch,
  record TEXT NOT NULL,
  record_id ANY NOT NULL,
  before TEXT,
  after TEXT
) STRICT;

-- The open batch. Empty the rest of the time: the triggers then have no batch to
-- give, and the write is refused.
CREATE TABLE writing (batch INTEGER NOT NULL REFERENCES batch) STRICT;
