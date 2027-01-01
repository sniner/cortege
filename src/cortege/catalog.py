"""The catalog: what the album.toml files say, in a database that can be searched."""

import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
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

# A channel that is off keeps its address for the next time.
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

# A picture belongs to a playlist, on air or not. If several channels play the same one,
# that of the first channel is taken.
PLAYLIST_ICON_SCHEMA = """
ALTER TABLE playlist ADD COLUMN icon BLOB;        -- PNG
ALTER TABLE playlist ADD COLUMN icon_stamp TEXT;  -- changes with the icon
UPDATE playlist SET (icon, icon_stamp) = (
    SELECT c.icon, c.icon_stamp FROM channel c
    WHERE c.playlist = playlist.id AND c.icon IS NOT NULL
    ORDER BY c.on_air DESC, c.position LIMIT 1
);
ALTER TABLE channel DROP COLUMN icon;
ALTER TABLE channel DROP COLUMN icon_stamp;
"""

# How loud each track is at its beginning and its end, see levels.py. This is not in the
# table track, because the rows there are written anew with every change of an album.toml.
LEVEL_SCHEMA = """
CREATE TABLE level (
    album TEXT NOT NULL REFERENCES album (id) ON DELETE CASCADE,
    track TEXT NOT NULL,
    stamp TEXT NOT NULL,           -- of the audio file; valid as long as track has it
    version INTEGER NOT NULL,      -- of the measurement
    duration REAL NOT NULL,        -- seconds, exactly
    loudness REAL,                 -- dB; NULL: the file is silent
    first REAL NOT NULL,           -- seconds; before it the file is silent
    last REAL NOT NULL,            -- seconds; after it the file is silent
    head BLOB NOT NULL,            -- levels from first on
    tail BLOB NOT NULL,            -- levels up to last
    silence_start REAL NOT NULL,   -- seconds; the longest silence between two sounds
    silence REAL NOT NULL,         -- its length in seconds, 0: none
    PRIMARY KEY (album, track)
);
ALTER TABLE play ADD COLUMN skip REAL NOT NULL DEFAULT 0;  -- seconds left out at the start
"""

BLEND_SCHEMA = "ALTER TABLE playlist ADD COLUMN blend TEXT NOT NULL DEFAULT 'normal';"

# What somebody has written down about a playlist, for themselves or for an AI.
NOTES_SCHEMA = "ALTER TABLE playlist ADD COLUMN notes TEXT NOT NULL DEFAULT '';"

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
    PLAYLIST_ICON_SCHEMA,
    LEVEL_SCHEMA,
    BLEND_SCHEMA,
    NOTES_SCHEMA,
)
VERSION = len(MIGRATIONS)

# The conditions a Filter can set and the orders to choose from, for the table album (a).
ALBUM_CONDITIONS = {
    "query": "a.id IN (SELECT id FROM album_text WHERE album_text MATCH :query)",
    "genre": "a.id IN (SELECT album FROM album_genre WHERE genre = :genre)",
    "artist": "a.id IN (SELECT album FROM album_name WHERE name = :artist)",
    "first_year": "a.year >= :first_year",
    "last_year": "a.year <= :last_year",
}
ALBUM_SORTS = {
    "artist": "a.artist_sort, a.year, a.title_sort",
    "title": "a.title_sort, a.artist_sort",
    "year": "a.year IS NULL, a.year, a.artist_sort, a.title_sort",
    "-year": "a.year IS NULL, a.year DESC, a.artist_sort, a.title_sort",
    "-added": "a.added DESC, a.artist_sort, a.year, a.title_sort",
    "-plays": "(SELECT count(*) FROM play p WHERE p.album = a.id AND NOT p.failed) DESC, "
    "a.artist_sort, a.year, a.title_sort",
}

# The same for the table track (t), joined with its album. What a track says about itself
# goes before what the album says.
TRACK_ARTIST = (
    "CASE WHEN t.artist = '[]' THEN a.artist_sort ELSE artist_key(t.artist) END"
)
TRACK_GENRES = "json_each(CASE WHEN t.genres = '[]' THEN a.genres ELSE t.genres END)"
TRACK_YEAR = "coalesce(nullif(CAST(substr(t.date, 1, 4) AS INTEGER), 0), a.year)"
TRACK_CONDITIONS = {
    "query": "track_text MATCH :query",
    "genre": f"EXISTS (SELECT 1 FROM {TRACK_GENRES} WHERE value = :genre)",
    # An artist also has the tracks with guests, which have names of their own.
    "artist": "(EXISTS (SELECT 1 FROM json_each(t.artist) WHERE value = :artist) "
    "OR EXISTS (SELECT 1 FROM json_each(a.artist) WHERE value = :artist))",
    "first_year": f"{TRACK_YEAR} >= :first_year",
    "last_year": f"{TRACK_YEAR} <= :last_year",
}
TRACK_SORTS = {
    # A word in the title counts more than one in the name of the album.
    "match": "bm25(track_text, 0, 0, 10, 5, 2, 1), a.artist_sort, a.year",
    "artist": f"{TRACK_ARTIST}, a.year, a.title_sort",
    "title": f"sort_key(t.title), {TRACK_ARTIST}",
    "year": f"{TRACK_YEAR} IS NULL, {TRACK_YEAR}, {TRACK_ARTIST}, a.title_sort",
    "-year": f"{TRACK_YEAR} IS NULL, {TRACK_YEAR} DESC, {TRACK_ARTIST}, a.title_sort",
    "-added": "a.added DESC, a.artist_sort, a.year, a.title_sort",
    "-plays": "(SELECT count(*) FROM play p WHERE p.album = t.album AND p.track = t.id "
    f"AND NOT p.failed) DESC, {TRACK_ARTIST}, a.year, a.title_sort",
}
# What was measured of a track (t), if its file is still the same. Without that, all of these
# columns are NULL.
LEVELS = "LEFT JOIN level l ON l.album = t.album AND l.track = t.id AND l.stamp = t.stamp"
# Those that levels.stored() needs.
LEVEL_COLUMNS = (
    "l.duration AS exact_duration, l.loudness, l.first, l.last, l.head, l.tail, "
    "l.silence_start, l.silence"
)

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
    con.create_function("sort_key", 1, sort_key, deterministic=True)
    con.create_function("artist_key", 1, artist_key, deterministic=True)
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
        con.execute("COMMIT")
    except BaseException:
        # After some errors, such as a full disk, SQLite has done that already. After
        # others the transaction is still open, also if it was COMMIT that failed.
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


def plain(name: str) -> str:
    """Without accents and case. locale.strxfrm() would know more letters, but it depends on
    the system: with musl, as in the container, it sorts by code point."""
    parts = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in parts if not unicodedata.combining(c))


def sort_key(name: str) -> str:
    """Without accents, case and a leading article."""
    return ARTICLE_RE.sub("", plain(name).strip())


def artist_key(artist: str) -> str:
    """The sort key for a JSON list of names."""
    return sort_key(text(artist))


def match(query: str) -> str | None:
    """Turn what a user types into an FTS5 query: every word has to occur, as the
    start of a word."""
    # File names from macOS have accents as characters of their own, which would end a word.
    words = WORD_RE.findall(unicodedata.normalize("NFC", query))
    return " ".join(f'"{w}"*' for w in words) or None


@dataclass(frozen=True)
class Filter:
    query: str = ""
    genre: str | None = None
    artist: str | None = None
    first_year: int | None = None
    last_year: int | None = None

    @property
    def values(self) -> dict[str, object]:
        """What is asked for, by the names of the conditions."""
        values = asdict(self)
        # Nothing but punctuation finds nothing.
        values["query"] = match(self.query) or '""' if self.query.strip() else None
        return {k: v for k, v in values.items() if v is not None}


def albums(
    con: sqlite3.Connection, wanted: Filter, sort: str, offset: int, limit: int
) -> tuple[int, list[sqlite3.Row]]:
    """Return how many albums there are and those from offset on."""
    conditions = ["NOT a.gone", *(ALBUM_CONDITIONS[k] for k in wanted.values)]
    source = f"FROM album a WHERE {' AND '.join(conditions)}"
    order = f"{ALBUM_SORTS[sort]}, a.id"
    return page(con, "a.*", source, order, wanted, offset, limit)


def find_tracks(
    con: sqlite3.Connection,
    wanted: Filter,
    sort: str | None,
    offset: int,
    limit: int,
) -> tuple[int, list[sqlite3.Row]]:
    """Return how many tracks there are and those from offset on, with their year and
    the columns of their album as album_title, album_artist, album_year and cover_stamp.

    Without sort, the best matches come first. If there is no query they are in the order
    of the artists, also with the sort "match".
    """
    values = wanted.values
    if "query" not in values and sort in (None, "match"):
        sort = "artist"
    conditions = [
        "NOT a.gone AND NOT t.missing",
        *(TRACK_CONDITIONS[k] for k in values),
    ]
    texts = "JOIN track_text x ON x.album = t.album AND x.id = t.id "
    source = (
        f"FROM track t JOIN album a ON a.id = t.album {LEVELS} "
        f"{texts if 'query' in values else ''}WHERE {' AND '.join(conditions)}"
    )
    columns = (
        f"t.*, {LEVEL_COLUMNS}, {TRACK_YEAR} AS year, a.title AS album_title, "
        "a.artist AS album_artist, a.year AS album_year, a.cover_stamp"
    )
    order = f"{TRACK_SORTS[sort or 'match']}, t.album, t.position"
    return page(con, columns, source, order, wanted, offset, limit)


def page(
    con: sqlite3.Connection,
    columns: str,
    source: str,
    order: str,
    wanted: Filter,
    offset: int,
    limit: int,
) -> tuple[int, list[sqlite3.Row]]:
    """Count all rows and read some of them."""
    values = wanted.values
    total = con.execute(f"SELECT count(*) {source}", values).fetchone()[0]
    rows = con.execute(
        f"SELECT {columns} {source} ORDER BY {order} LIMIT :limit OFFSET :offset",
        {**values, "limit": limit, "offset": offset},
    )
    return total, rows.fetchall()


def album(con: sqlite3.Connection, album_id: str) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM album WHERE id = ?", [album_id]).fetchone()


def tracks(con: sqlite3.Connection, album_id: str) -> list[sqlite3.Row]:
    return con.execute(
        f"SELECT t.*, {LEVEL_COLUMNS} FROM track t {LEVELS} "
        "WHERE t.album = ? ORDER BY t.position",
        [album_id],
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


@dataclass
class Count:
    """How many albums and tracks have a genre or are from a decade."""

    albums: int = 0
    tracks: int = 0


def genres(con: sqlite3.Connection) -> dict[str, Count]:
    albums = con.execute(
        "SELECT genre, count(*) FROM album_genre g JOIN album a ON a.id = g.album "
        "WHERE NOT a.gone GROUP BY genre"
    )
    tracks = con.execute(
        "SELECT value, count(*) FROM track t JOIN album a ON a.id = t.album, "
        f"{TRACK_GENRES} WHERE NOT a.gone AND NOT t.missing GROUP BY value"
    )
    return counts(albums, tracks)


def decades(con: sqlite3.Connection) -> dict[str, Count]:
    albums = con.execute(
        "SELECT year / 10 * 10, count(*) FROM album WHERE year AND NOT gone GROUP BY 1"
    )
    tracks = con.execute(
        f"SELECT {TRACK_YEAR} / 10 * 10, count(*) "
        "FROM track t JOIN album a ON a.id = t.album "
        f"WHERE {TRACK_YEAR} AND NOT a.gone AND NOT t.missing GROUP BY 1"
    )
    return counts(albums, tracks)


def counts(
    albums: Iterable[tuple[object, int]], tracks: Iterable[tuple[object, int]]
) -> dict[str, Count]:
    """Bring both together, in alphabetical order."""
    found: defaultdict[str, Count] = defaultdict(Count)
    for name, number in albums:
        found[str(name)].albums = number
    for name, number in tracks:
        found[str(name)].tracks = number
    return {name: found[name] for name in sorted(found, key=str.casefold)}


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
