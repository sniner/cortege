"""The catalog: what the album.toml files say, in a database that can be searched."""

import json
import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

NAME = "cortege.db"

# Albums and tracks that are no longer in the library stay, marked as gone or missing:
# playlists refer to them, and they may come back.
SCHEMA = """
CREATE TABLE album (
    id TEXT PRIMARY KEY,
    folder TEXT NOT NULL,          -- relative to the library, as the disk has it
    title TEXT NOT NULL,
    artist TEXT NOT NULL,          -- names as a JSON list, as in all such columns
    artist_sort TEXT NOT NULL,
    title_sort TEXT NOT NULL,
    date TEXT,
    year INTEGER,
    edition_date TEXT,
    genres TEXT NOT NULL,
    musicbrainz TEXT,
    cover TEXT,                    -- relative to the folder; NULL: none, or in the audio
    cover_stamp TEXT,              -- changes with the picture; NULL: there is none
    stamp TEXT NOT NULL,           -- of the album.toml
    added TEXT NOT NULL,
    gone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX album_by_artist ON album (artist_sort, year, title_sort);
CREATE TABLE track (
    album TEXT NOT NULL REFERENCES album (id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    position INTEGER NOT NULL,
    file TEXT NOT NULL,
    title TEXT NOT NULL,
    disc INTEGER,
    artist TEXT NOT NULL,          -- empty if the same as for the album, as in album.toml
    composer TEXT NOT NULL,
    performer TEXT NOT NULL,
    conductor TEXT NOT NULL,
    date TEXT,
    genres TEXT NOT NULL,
    missing INTEGER NOT NULL DEFAULT 0,
    stamp TEXT,                    -- of the audio file when it was read
    duration REAL,
    format TEXT,
    bitrate INTEGER,
    sample_rate INTEGER,
    bit_depth INTEGER,
    PRIMARY KEY (album, id)
) WITHOUT ROWID;
CREATE TABLE album_genre (
    album TEXT NOT NULL REFERENCES album (id) ON DELETE CASCADE,
    genre TEXT NOT NULL,
    PRIMARY KEY (genre, album)
) WITHOUT ROWID;
CREATE TABLE album_name (          -- artists of the album and of its tracks
    album TEXT NOT NULL REFERENCES album (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    PRIMARY KEY (name, album)
) WITHOUT ROWID;
CREATE VIRTUAL TABLE album_text USING fts5 (
    id UNINDEXED, title, artist, tokenize = 'unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE track_text USING fts5 (
    album UNINDEXED, id UNINDEXED, title, artist, album_title, credits,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""

RADIO_SCHEMA = """
ALTER TABLE track ADD COLUMN track_gain REAL;     -- ReplayGain in dB
ALTER TABLE track ADD COLUMN track_peak REAL;     -- 1.0 is full scale
ALTER TABLE track ADD COLUMN album_gain REAL;
ALTER TABLE track ADD COLUMN album_peak REAL;
UPDATE track SET stamp = NULL;                    -- the next scan reads the gain
CREATE TABLE playlist (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    graph TEXT NOT NULL,           -- nodes and edges as JSON
    changed TEXT NOT NULL
);
CREATE TABLE channel (
    id TEXT PRIMARY KEY,           -- as in the addresses of its streams
    name TEXT NOT NULL,
    position INTEGER NOT NULL,     -- in the list of channels
    playlist INTEGER NOT NULL REFERENCES playlist (id),
    ahead TEXT                     -- nodes to be played next, as a JSON list
);
-- What the channels have played. Neither the channel nor the track is a foreign
-- key, because the plays are kept when a channel is deleted.
CREATE TABLE play (
    id INTEGER PRIMARY KEY,
    channel TEXT NOT NULL,
    node TEXT NOT NULL,            -- of the playlist
    album TEXT NOT NULL,           -- empty for a clip
    track TEXT NOT NULL,
    start REAL NOT NULL,           -- Unix time
    duration REAL NOT NULL,
    gain REAL NOT NULL,            -- dB
    failed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX play_by_channel ON play (channel, start);
CREATE INDEX play_by_track ON play (album, track, start);
CREATE TABLE audience (            -- a row whenever the number changes
    channel TEXT NOT NULL,
    time REAL NOT NULL,
    listeners INTEGER NOT NULL,
    PRIMARY KEY (channel, time)
) WITHOUT ROWID;
"""

ICON_SCHEMA = """
ALTER TABLE channel ADD COLUMN icon BLOB;         -- PNG
ALTER TABLE channel ADD COLUMN icon_stamp TEXT;   -- changes with the icon
"""

NESTED_SCHEMA = """
CREATE TABLE part (                -- which playlists are in which, taken from graph
    playlist INTEGER NOT NULL REFERENCES playlist (id) ON DELETE CASCADE,
    contains INTEGER NOT NULL REFERENCES playlist (id),
    PRIMARY KEY (playlist, contains)
) WITHOUT ROWID;
CREATE INDEX part_by_contained ON part (contains);
"""

# A channel that is off keeps its address and its icon for the next time.
ON_AIR_SCHEMA = "ALTER TABLE channel ADD COLUMN on_air INTEGER NOT NULL DEFAULT 1;"

CLIP_SCHEMA = """
CREATE TABLE clip (                -- files that were played once, see clips.py
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    duration REAL NOT NULL,
    gain REAL NOT NULL             -- dB
);
"""

ACCOUNT_SCHEMA = """
CREATE TABLE account (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key TEXT NOT NULL UNIQUE,      -- the name without case
    password TEXT NOT NULL,        -- hash, see accounts.py
    role TEXT NOT NULL,
    locked INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,         -- Unix time
    used REAL                      -- last use of a session or a token
);
CREATE TABLE session (             -- a browser that is signed in
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account INTEGER NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    hash TEXT NOT NULL UNIQUE,     -- of the secret in the cookie
    device TEXT NOT NULL,
    created REAL NOT NULL,
    used REAL NOT NULL
);
CREATE INDEX session_by_account ON session (account);
CREATE TABLE token (               -- for players that cannot sign in
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account INTEGER NOT NULL REFERENCES account (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    secret TEXT NOT NULL UNIQUE,   -- readable, because its owner can look it up
    created REAL NOT NULL,
    used REAL,
    UNIQUE (account, name)
);
-- Whether people without an account can listen.
ALTER TABLE channel ADD COLUMN open INTEGER NOT NULL DEFAULT 0;
"""

# There were two roles before, and "edit" was the one that manages the accounts.
ADMIN_SCHEMA = "UPDATE account SET role = 'admin' WHERE role = 'edit';"

# What a token is good for. If that is more than listening, secret is only its hash.
TOKEN_ROLE_SCHEMA = "ALTER TABLE token ADD COLUMN role TEXT NOT NULL DEFAULT 'listen';"

# Entry n brings a database from version n to n + 1.
MIGRATIONS = (
    SCHEMA,
    RADIO_SCHEMA,
    ICON_SCHEMA,
    NESTED_SCHEMA,
    ON_AIR_SCHEMA,
    CLIP_SCHEMA,
    ACCOUNT_SCHEMA,
    ADMIN_SCHEMA,
    TOKEN_ROLE_SCHEMA,
)
VERSION = len(MIGRATIONS)

SORTS = {
    "artist": "a.artist_sort, a.year, a.title_sort",
    "title": "a.title_sort, a.artist_sort",
    "year": "a.year IS NULL, a.year, a.artist_sort, a.title_sort",
    "-year": "a.year IS NULL, a.year DESC, a.artist_sort, a.title_sort",
    "-added": "a.added DESC, a.artist_sort, a.year, a.title_sort",
    "-plays": "(SELECT count(*) FROM play p WHERE p.album = a.id AND NOT p.failed) DESC, "
    "a.artist_sort, a.year, a.title_sort",
}
ARTICLE_RE = re.compile(r"^(?:the|die|der|das)\s+(?=\S)")
WORD_RE = re.compile(r"[^\W_]+")


class CatalogError(Exception):
    """The database cannot be used; the message says why."""


def connect(path: Path, *, any_thread: bool = False) -> sqlite3.Connection:
    """Open the database, creating it if there is none yet.

    With any_thread, the caller makes sure that only one thread uses the connection
    at a time.
    """
    con = sqlite3.connect(
        path,
        timeout=30,
        isolation_level=None,
        check_same_thread=not any_thread,
    )
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    if version(con) < VERSION:
        with transaction(con):
            # Another process may have done it in the meantime.
            for script in MIGRATIONS[version(con) :]:
                for statement in statements(script):
                    con.execute(statement)
            con.execute(f"PRAGMA user_version = {VERSION}")
    elif (newer := version(con)) > VERSION:
        con.close()
        raise CatalogError(
            f"{path} has version {newer}, this cortege only knows up to {VERSION}; "
            "upgrade cortege"
        )
    return con


def version(con: sqlite3.Connection) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def statements(script: str) -> Iterator[str]:
    """executescript() would end the transaction the statements have to run in."""
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ""


@contextmanager
def transaction(con: sqlite3.Connection) -> Iterator[None]:
    """Store all changes or none. Within another transaction it is a part of that one."""
    if con.in_transaction:
        yield
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def sort_key(name: str) -> str:
    """Without accents, case and a leading article."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return ARTICLE_RE.sub("", plain.strip())


def match(query: str) -> str | None:
    """Turn what a user types into an FTS5 query: every word has to occur, as the
    start of a word."""
    words = WORD_RE.findall(query)
    return " ".join(f'"{w}"*' for w in words) or None


@dataclass(frozen=True)
class Filter:
    query: str = ""
    genre: str | None = None
    artist: str | None = None
    first_year: int | None = None
    last_year: int | None = None

    def where(self) -> tuple[str, list[object]]:
        """The conditions for the album table, named a, and their values."""
        conditions = ["NOT a.gone"]
        values: list[object] = []

        def add(condition: str, value: object) -> None:
            conditions.append(condition)
            values.append(value)

        if self.query.strip():
            add(
                "a.id IN (SELECT id FROM album_text WHERE album_text MATCH ?)",
                # Nothing but punctuation finds nothing.
                match(self.query) or '""',
            )
        if self.genre is not None:
            add("a.id IN (SELECT album FROM album_genre WHERE genre = ?)", self.genre)
        if self.artist is not None:
            add("a.id IN (SELECT album FROM album_name WHERE name = ?)", self.artist)
        if self.first_year is not None:
            add("a.year >= ?", self.first_year)
        if self.last_year is not None:
            add("a.year <= ?", self.last_year)
        return " AND ".join(conditions), values


def albums(
    con: sqlite3.Connection, wanted: Filter, sort: str, offset: int, limit: int
) -> tuple[int, list[sqlite3.Row]]:
    """Return how many albums there are and those from offset on."""
    where, values = wanted.where()
    total = con.execute(f"SELECT count(*) FROM album a WHERE {where}", values)
    rows = con.execute(
        f"SELECT a.* FROM album a WHERE {where} ORDER BY {SORTS[sort]}, a.id "
        "LIMIT ? OFFSET ?",
        [*values, limit, offset],
    )
    return total.fetchone()[0], rows.fetchall()


def album(con: sqlite3.Connection, album_id: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM album WHERE id = ?", [album_id]).fetchone()


def tracks(con: sqlite3.Connection, album_id: str) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT * FROM track WHERE album = ? ORDER BY position", [album_id]
    ).fetchall()


def plays(con: sqlite3.Connection, album_id: str) -> dict[str, sqlite3.Row]:
    """How often each track of an album was played (count), when last (start) and on
    which channel (channel, its id if it has been deleted)."""
    # With max() SQLite takes the other columns from the row that has the maximum.
    rows = con.execute(
        "SELECT p.track, count(*) AS count, max(p.start) AS start, "
        "coalesce(c.name, p.channel) AS channel "
        "FROM play p LEFT JOIN channel c ON c.id = p.channel "
        "WHERE p.album = ? AND NOT p.failed GROUP BY p.track",
        [album_id],
    )
    return {r["track"]: r for r in rows}


def first_file(con: sqlite3.Connection, album_id: str) -> str | None:
    row = con.execute(
        "SELECT file FROM track WHERE album = ? AND NOT missing ORDER BY position LIMIT 1",
        [album_id],
    ).fetchone()
    return row["file"] if row else None


def find_tracks(
    con: sqlite3.Connection, query: str, limit: int
) -> tuple[int, list[sqlite3.Row]]:
    """Return how many tracks match, and the best with the columns of their album
    as album_title, album_artist, album_year and cover_stamp."""
    if (wanted := match(query)) is None:
        return 0, []
    source = (
        "FROM track_text x JOIN track t ON t.album = x.album AND t.id = x.id "
        "JOIN album a ON a.id = t.album "
        "WHERE track_text MATCH ? AND NOT a.gone AND NOT t.missing"
    )
    total = con.execute(f"SELECT count(*) {source}", [wanted]).fetchone()[0]
    # A word in the title counts more than one in the name of the album.
    rows = con.execute(
        "SELECT t.*, a.title AS album_title, a.artist AS album_artist, "
        f"a.year AS album_year, a.cover_stamp {source} "
        "ORDER BY bm25(track_text, 0, 0, 10, 5, 2, 1), a.artist_sort, a.year, t.position "
        "LIMIT ?",
        [wanted, limit],
    )
    return total, rows.fetchall()


def genres(con: sqlite3.Connection) -> list[tuple[str, int]]:
    rows = con.execute(
        "SELECT genre, count(*) FROM album_genre g JOIN album a ON a.id = g.album "
        "WHERE NOT a.gone GROUP BY genre ORDER BY genre COLLATE NOCASE"
    )
    return [(genre, count) for genre, count in rows]


def decades(con: sqlite3.Connection) -> list[tuple[int, int]]:
    rows = con.execute(
        "SELECT year / 10 * 10, count(*) FROM album WHERE year AND NOT gone "
        "GROUP BY 1 ORDER BY 1"
    )
    return [(decade, count) for decade, count in rows]


@dataclass(frozen=True)
class Totals:
    albums: int
    artists: int
    tracks: int
    duration: float


def totals(con: sqlite3.Connection) -> Totals:
    count, artists = con.execute(
        "SELECT count(*), count(DISTINCT artist_sort) FROM album WHERE NOT gone"
    ).fetchone()
    tracks, duration = con.execute(
        "SELECT count(*), total(t.duration) FROM track t JOIN album a ON a.id = t.album "
        "WHERE NOT a.gone AND NOT t.missing"
    ).fetchone()
    return Totals(count, artists, tracks, duration)


def index_texts(con: sqlite3.Connection) -> None:
    """Fill the tables for the search anew; takes well below a second."""
    con.execute("DELETE FROM album_text")
    con.execute("DELETE FROM track_text")
    found = {row["id"]: row for row in con.execute("SELECT * FROM album")}
    con.executemany(
        "INSERT INTO album_text VALUES (?, ?, ?)",
        ((a["id"], a["title"], text(a["artist"])) for a in found.values()),
    )

    def rows() -> Iterator[tuple[str, ...]]:
        for t in con.execute("SELECT * FROM track").fetchall():
            a = found[t["album"]]
            artist = names(t["artist"]) or names(a["artist"])
            credits = [
                *names(t["composer"]),
                *names(t["performer"]),
                *names(t["conductor"]),
                # Finds a track of a compilation by the name the album goes by.
                *names(a["artist"]),
            ]
            yield (
                t["album"],
                t["id"],
                t["title"],
                " ".join(artist),
                a["title"],
                " ".join(credits),
            )

    con.executemany("INSERT INTO track_text VALUES (?, ?, ?, ?, ?, ?)", rows())


def names(column: str) -> list[str]:
    return json.loads(column)


def text(column: str) -> str:
    return " ".join(names(column))
