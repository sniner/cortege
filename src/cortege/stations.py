"""Playlists and channels in the database."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from threnody import nfc

from . import catalog
from .playlist import END, START, Edge, Nested, Node, Playlist
from .segue import Blending

SLUG_RE = re.compile(r"[^a-z0-9]+")
COPY_RE = re.compile(r" copy( [0-9]+)?$")
MAX_NAME = 80  # characters
MAX_NOTES = 5000  # characters

STORED = "SELECT id, name, changed, graph, icon_stamp, blend, notes FROM playlist"
# The beginning of a query that has to know where a track is used. The table used has every
# track of a playlist, with the rank 2 if a channel on air can play it and 1 if not.
USED = """
WITH RECURSIVE
heard (playlist) AS (
    SELECT playlist FROM channel WHERE on_air
    UNION SELECT part.contains FROM part JOIN heard ON part.playlist = heard.playlist
),
used (track, rank) AS (
    SELECT node.value ->> 'track', max(1 + (p.id IN (SELECT playlist FROM heard)))
    FROM playlist p, json_each(p.graph, '$.nodes') node GROUP BY 1
)
"""


class StationError(Exception):
    """A playlist or channel cannot be stored; the message says why."""


class NotFound(StationError):
    """There is no such playlist or channel."""


class Conflict(StationError):
    """The change does not go together with what is stored."""


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    playlist: int
    changed: str  # when the playlist or one in it was changed last
    icon: str | None = None  # stamp of the icon of its playlist
    parts: frozenset[int] = frozenset()  # its playlist and all playlists in that
    open: bool = False  # also for people without an account
    blend: Blending = Blending.NORMAL  # that of its playlist, not of those in it


@dataclass(frozen=True)
class StoredPlaylist:
    id: int
    name: str
    changed: str  # names this version
    graph: str  # for from_json()
    icon: str | None  # stamp of its own picture
    blend: Blending
    notes: str


@dataclass(frozen=True)
class Use:
    """A playlist that has a certain track."""

    playlist: int
    name: str
    times: int


def reference(album: str, track: str) -> str:
    """The name of a track in a playlist. Album ids contain no slash."""
    return f"{album}/{track}"


def split(track: str) -> tuple[str, str]:
    album, _, id = track.partition("/")
    return album, id


def to_json(playlist: Playlist) -> str:
    nodes = [
        {"id": n.id, "track": n.track}
        if n.playlist is None
        else {"id": n.id, "playlist": n.playlist}
        for n in playlist.nodes.values()
    ]
    edges = [
        {"source": e.source, "target": e.target, "weight": e.weight}
        for source in (START, *playlist.nodes)
        for e in playlist.after(source)
    ]
    return json.dumps({"nodes": nodes, "edges": edges}, ensure_ascii=False)


def from_json(graph: str) -> Playlist:
    """Raises PlaylistError if the graph cannot be played."""
    data = json.loads(graph)
    return Playlist(
        [Node(**n) for n in data["nodes"]], [Edge(**e) for e in data["edges"]]
    )


def in_order(tracks: Iterable[str]) -> Playlist:
    """A playlist without branches."""
    nodes = [Node(str(i), track) for i, track in enumerate(tracks, start=1)]
    stops = [START, *(n.id for n in nodes), END]
    pairs = zip(stops, stops[1:], strict=False) if nodes else ()
    return Playlist(nodes, [Edge(a, b) for a, b in pairs])


def empty() -> Playlist:
    """A playlist to be filled. A channel with it has nothing to play."""
    return Playlist([], [Edge(START, END)])


def playlists(con: sqlite3.Connection) -> list[StoredPlaylist]:
    return [_stored(row) for row in con.execute(STORED)]


def playlist(con: sqlite3.Connection, id: int) -> StoredPlaylist:
    row = con.execute(f"{STORED} WHERE id = ?", [id]).fetchone()
    if row is None:
        raise NotFound("there is no such playlist")
    return _stored(row)


def _stored(row: sqlite3.Row) -> StoredPlaylist:
    return StoredPlaylist(
        row["id"],
        row["name"],
        row["changed"],
        row["graph"],
        row["icon_stamp"],
        Blending(row["blend"]),
        row["notes"],
    )


def named(con: sqlite3.Connection, name: str) -> int | None:
    """The id of the playlist with a name in NFC. In an older database, names can be in
    another form."""
    rows = con.execute("SELECT id, name FROM playlist")
    return next((r["id"] for r in rows if nfc(r["name"]) == name), None)


def save_playlist(
    con: sqlite3.Connection, name: str, playlist: Playlist, *, replace: bool = False
) -> int:
    now = datetime.now(UTC).isoformat()
    name = nfc(name)
    with catalog.transaction(con):
        known = named(con, name)
        if known is None:
            cursor = con.execute(
                "INSERT INTO playlist (name, graph, changed) VALUES (?, ?, ?)",
                [name, to_json(playlist), now],
            )
            assert cursor.lastrowid is not None
            id = cursor.lastrowid
        elif replace:
            id = known
            con.execute(
                "UPDATE playlist SET graph = ?, changed = ? WHERE id = ?",
                [to_json(playlist), now, id],
            )
        else:
            raise Conflict(f"there is a playlist {name!r} already")
        _store_parts(con, id, playlist)
    return id


def copy_playlist(con: sqlite3.Connection, id: int) -> int:
    """Store a copy under a name of its own. The playlists in it are the same as in the
    original, not copies."""
    original = playlist(con, id)
    copy = save_playlist(con, free_name(con, original.name), from_json(original.graph))
    con.execute(
        "UPDATE playlist SET (blend, notes) = "
        "(SELECT blend, notes FROM playlist WHERE id = ?) WHERE id = ?",
        [id, copy],
    )
    return copy


def free_name(con: sqlite3.Connection, name: str) -> str:
    """The name if no playlist has it, or else one for a copy."""
    taken = {nfc(r["name"]) for r in con.execute("SELECT name FROM playlist")}
    original, free = COPY_RE.sub("", name), name
    ending = " copy"
    number = 1
    while free in taken:
        free = original[: MAX_NAME - len(ending)] + ending
        number += 1
        ending = f" copy {number}"
    return free


def _store_parts(con: sqlite3.Connection, id: int, playlist: Playlist) -> None:
    contained = {n.playlist for n in playlist.nodes.values() if n.playlist is not None}
    for part in contained:
        row = con.execute("SELECT name FROM playlist WHERE id = ?", [part]).fetchone()
        if row is None:
            raise NotFound(f"there is no playlist {part}")
        if id in parts(con, part):
            raise StationError(
                f"{row['name']} cannot be part of this playlist, because it contains it"
                if part != id
                else "a playlist cannot be part of itself"
            )
    con.execute("DELETE FROM part WHERE playlist = ?", [id])
    con.executemany("INSERT INTO part VALUES (?, ?)", [(id, part) for part in contained])


def parts(con: sqlite3.Connection, id: int) -> frozenset[int]:
    """The playlist and all playlists in it, also through others."""
    rows = con.execute(
        "WITH RECURSIVE found (id) AS (SELECT ? UNION "
        "SELECT p.contains FROM part p JOIN found f ON p.playlist = f.id) "
        "SELECT id FROM found",
        [id],
    )
    return frozenset(r["id"] for r in rows)


def users(con: sqlite3.Connection, id: int) -> list[str]:
    """The names of the playlists that have this one as a part."""
    rows = con.execute(
        "SELECT p.name FROM part JOIN playlist p ON p.id = part.playlist "
        "WHERE part.contains = ? ORDER BY p.name COLLATE NOCASE",
        [id],
    )
    return [r["name"] for r in rows]


def uses(con: sqlite3.Connection, tracks: Iterable[str]) -> dict[str, list[Use]]:
    """The playlists that have the tracks themselves, not through another playlist."""
    rows = con.execute(
        "SELECT n.value ->> 'track' AS track, p.id, p.name, count(*) AS times "
        "FROM playlist p, json_each(p.graph, '$.nodes') n "
        "WHERE n.value ->> 'track' IN (SELECT value FROM json_each(?)) "
        "GROUP BY 1, p.id",
        [json.dumps(list(tracks))],
    )
    found: dict[str, list[Use]] = {}
    for row in rows:
        use = Use(row["id"], row["name"], row["times"])
        found.setdefault(row["track"], []).append(use)
    return found


def load_nested(con: sqlite3.Connection, id: int) -> Nested:
    return Nested(id, {part: load_playlist(con, part) for part in parts(con, id)})


def load_playlist(con: sqlite3.Connection, id: int) -> Playlist:
    row = con.execute("SELECT graph FROM playlist WHERE id = ?", [id]).fetchone()
    if row is None:
        raise NotFound(f"there is no playlist {id}")
    return from_json(row["graph"])


def change_playlist(
    con: sqlite3.Connection, id: int, name: str, playlist: Playlist, base: str
) -> str:
    """Store a new version and return when it was changed. base is the same of the
    version it was made from; if that is not the current one, Conflict is raised."""
    now = datetime.now(UTC).isoformat()
    name = nfc(name)
    with catalog.transaction(con):
        row = con.execute(
            "SELECT name, changed FROM playlist WHERE id = ?", [id]
        ).fetchone()
        if row is None:
            raise NotFound("the playlist has been deleted")
        if row["changed"] != base:
            raise Conflict("the playlist has been changed elsewhere in the meantime")
        if named(con, name) not in (None, id):
            raise Conflict(f"there is a playlist {name!r} already")
        con.execute(
            "UPDATE playlist SET name = ?, graph = ?, changed = ? WHERE id = ?",
            [name, to_json(playlist), now, id],
        )
        con.execute(
            "UPDATE channel SET name = ? WHERE playlist = ? AND name = ?",
            [name, id, row["name"]],
        )
        _store_parts(con, id, playlist)
    return now


def delete_playlist(con: sqlite3.Connection, id: int) -> None:
    if any(c.playlist == id for c in channels(con)):
        raise Conflict("the playlist is on air, switch that off first")
    if used := users(con, id):
        raise Conflict(f"the playlist is part of {', '.join(used)}")
    with catalog.transaction(con):
        con.execute("DELETE FROM channel WHERE playlist = ?", [id])
        if not con.execute("DELETE FROM playlist WHERE id = ?", [id]).rowcount:
            raise NotFound("there is no such playlist")


def put_on_air(con: sqlite3.Connection, playlist: int) -> None:
    """Start the channel of the playlist; it is created the first time."""
    with catalog.transaction(con):
        row = con.execute("SELECT name FROM playlist WHERE id = ?", [playlist]).fetchone()
        if row is None:
            raise NotFound("there is no such playlist")
        if con.execute(
            "UPDATE channel SET on_air = 1 WHERE playlist = ?", [playlist]
        ).rowcount:
            return
        taken = {r["id"] for r in con.execute("SELECT id FROM channel")}
        address = first = slug(row["name"]) or f"playlist-{playlist}"
        number = 1
        while address in taken:
            number += 1
            address = f"{first}-{number}"
        _insert_channel(con, address, row["name"], playlist)


def take_off_air(con: sqlite3.Connection, playlist: int) -> None:
    con.execute("UPDATE channel SET on_air = 0 WHERE playlist = ?", [playlist])


def set_open(con: sqlite3.Connection, id: str, open: bool) -> None:
    """Let people without an account listen to the channel, or no longer."""
    if not con.execute("UPDATE channel SET open = ? WHERE id = ?", [open, id]).rowcount:
        raise NotFound("there is no such channel")


def slug(name: str) -> str:
    return SLUG_RE.sub("-", catalog.plain(name)).strip("-")


def add_channel(con: sqlite3.Connection, name: str, playlist: int) -> str:
    """Return the id, which is made from the name and part of the addresses."""
    if not (id := slug(name)):
        raise StationError(f"{name!r} has no letter or digit for the address")
    try:
        _insert_channel(con, id, nfc(name), playlist)
    except sqlite3.IntegrityError:
        if any(c.id == id for c in channels(con, all=True)):
            raise Conflict(
                f"there is a channel with the address {id!r} already"
            ) from None
        raise NotFound("there is no such playlist") from None
    return id


def _insert_channel(con: sqlite3.Connection, id: str, name: str, playlist: int) -> None:
    con.execute(
        "INSERT INTO channel (id, name, position, playlist) VALUES "
        "(?, ?, (SELECT coalesce(max(position), 0) + 1 FROM channel), ?)",
        [id, name, playlist],
    )


def change_channel(con: sqlite3.Connection, id: str, name: str, playlist: int) -> None:
    """Also puts it on air. The id stays, or the addresses people have stored would no
    longer work."""
    try:
        cursor = con.execute(
            "UPDATE channel SET name = ?, playlist = ?, on_air = 1 WHERE id = ?",
            [name, playlist, id],
        )
    except sqlite3.IntegrityError:
        raise NotFound("there is no such playlist") from None
    if not cursor.rowcount:
        raise NotFound("there is no such channel")


def stamp(png: bytes | None) -> str | None:
    """What is stored as the stamp of a picture."""
    return hashlib.sha256(png).hexdigest()[:16] if png else None


def set_icon(con: sqlite3.Connection, playlist: int, png: bytes | None) -> None:
    """Give the playlist a picture of its own, or remove that with None."""
    if not con.execute(
        "UPDATE playlist SET icon = ?, icon_stamp = ? WHERE id = ?",
        [png, stamp(png), playlist],
    ).rowcount:
        raise NotFound("there is no such playlist")


def set_blend(con: sqlite3.Connection, playlist: int, blend: Blending) -> None:
    """Choose how the tracks of the playlist go over into each other."""
    if not con.execute(
        "UPDATE playlist SET blend = ? WHERE id = ?", [blend, playlist]
    ).rowcount:
        raise NotFound("there is no such playlist")


def set_notes(con: sqlite3.Connection, playlist: int, notes: str, before: str) -> None:
    """Replace the notes on the playlist. before are those the new ones were made from; if
    they are not the current ones, Conflict is raised."""
    if con.execute(
        "UPDATE playlist SET notes = ? WHERE id = ? AND notes = ?",
        [nfc(notes), playlist, nfc(before)],
    ).rowcount:
        return
    if con.execute("SELECT 1 FROM playlist WHERE id = ?", [playlist]).fetchone():
        raise Conflict("the notes have been changed elsewhere in the meantime")
    raise NotFound("there is no such playlist")


def icon(con: sqlite3.Connection, playlist: int, stamp: str) -> bytes | None:
    row = con.execute(
        "SELECT icon FROM playlist WHERE id = ? AND icon_stamp = ?", [playlist, stamp]
    ).fetchone()
    return row["icon"] if row else None


def audience(
    con: sqlite3.Connection, id: str, start: float, end: float
) -> list[tuple[float, int]]:
    """The number of listeners at start and at every change until end."""
    before = con.execute(
        "SELECT listeners FROM audience WHERE channel = ? AND time <= ? "
        "ORDER BY time DESC LIMIT 1",
        [id, start],
    ).fetchone()
    rows = con.execute(
        "SELECT time, listeners FROM audience WHERE channel = ? AND time > ? "
        "AND time <= ? ORDER BY time",
        [id, start, end],
    )
    first = (start, before["listeners"] if before else 0)
    return [first, *((r["time"], r["listeners"]) for r in rows)]


def channels(con: sqlite3.Connection, *, all: bool = False) -> list[Channel]:
    """The channels that are on air, or all of them."""
    found = []
    for row in con.execute(
        "SELECT c.id, c.name, c.playlist, p.icon_stamp, c.open, p.blend FROM channel c "
        "JOIN playlist p ON p.id = c.playlist WHERE c.on_air OR ? "
        "ORDER BY c.position, c.name",
        [all],
    ).fetchall():
        contained = parts(con, row["playlist"])
        # The text of the times sorts like the times.
        changed = max(
            con.execute("SELECT changed FROM playlist WHERE id = ?", [part]).fetchone()[0]
            for part in contained
        )
        found.append(
            Channel(
                row["id"],
                row["name"],
                row["playlist"],
                changed,
                row["icon_stamp"],
                contained,
                bool(row["open"]),
                Blending(row["blend"]),
            )
        )
    return found


def find_paths(
    con: sqlite3.Connection, library: Path, lines: Iterable[str]
) -> tuple[list[str], list[str]]:
    """Return the tracks for the lines of an M3U or plain text file, and the paths
    that are not in the catalog."""
    known = {
        nfc(f"{row['folder']}/{row['file']}"): reference(row["album"], row["id"])
        for row in con.execute(
            "SELECT t.album, t.id, t.file, a.folder FROM track t "
            "JOIN album a ON a.id = t.album WHERE NOT a.gone AND NOT t.missing"
        )
    }
    tracks: list[str] = []
    unknown: list[str] = []
    for line in lines:
        path = line.strip().removeprefix("\ufeff")
        if not path or path.startswith("#"):
            continue
        if Path(path).is_relative_to(library):
            path = Path(path).relative_to(library).as_posix()
        if track := known.get(nfc(path)):
            tracks.append(track)
        else:
            unknown.append(path)
    return tracks, unknown


def track_rows(con: sqlite3.Connection, tracks: Iterable[str]) -> dict[str, sqlite3.Row]:
    """The tracks with the columns of their album, as catalog.find_tracks() has them."""
    wanted = json.dumps([split(track) for track in set(tracks)])
    rows = con.execute(
        f"SELECT t.*, {catalog.LEVEL_COLUMNS}, a.title AS album_title, "
        "a.artist AS album_artist, a.year AS album_year, a.cover_stamp, a.folder, a.gone "
        "FROM json_each(?) w "
        "JOIN track t ON t.album = w.value ->> 0 AND t.id = w.value ->> 1 "
        f"JOIN album a ON a.id = t.album {catalog.LEVELS}",
        [wanted],
    )
    return {reference(row["album"], row["id"]): row for row in rows}
