"""Reading the library into the catalog."""

import concurrent.futures
import json
import logging
import os
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path

from threnody import TagError, is_audio, is_skipped, nfc

from . import audio, catalog
from .albumfile import NAME, Album, AlbumFileError, Track, read_album
from .covers import has_embedded

# A scan that misses more albums than this share of those known, and more than
# GONE_MIN, changes nothing: probably a disk or a share is not there.
GONE_SHARE = 0.05
GONE_MIN = 3
BATCH = 200  # audio files per transaction
COVERS = 50  # albums per transaction when looking for covers

log = logging.getLogger(__name__)

# Called with what is being done, how much of it is done and how much there is, 0 if
# that is not known.
Progress = Callable[[str, int, int], None]


# For messages that are shown by the command and in the studio.
UPDATE = 'press "Update library" in the studio or run `cortege describe`'


class ScanRefused(Exception):
    """The library does not look complete."""

    def __init__(self, gone: int, known: int, library: Path) -> None:
        super().__init__(
            f"{gone:,} of {known:,} albums are gone from {library}, so the database was "
            "not changed; check that all of the library is there"
        )
        self.gone = gone


@dataclass
class Result:
    albums: int = 0
    new: int = 0
    changed: int = 0
    gone: int = 0
    read: int = 0  # audio files
    # What is wrong with an album, by its folder.
    problems: list[tuple[str, str]] = field(default_factory=list)
    undescribed: list[str] = field(default_factory=list)  # folders without album.toml

    def verdict(self) -> str:
        text = (
            f"{self.albums:,} albums: {self.new:,} new, {self.changed:,} changed, "
            f"{self.gone:,} gone; {self.read:,} audio files read"
        )
        if self.undescribed:
            text += (
                f"; {len(self.undescribed):,} folders with music have no album.toml yet, "
                "run `cortege describe`"
            )
        if self.problems:
            text += f"; {len(self.problems):,} problems"
        return text


@dataclass
class Discovery:
    albums: dict[Path, os.stat_result] = field(default_factory=dict)
    # NFC form of the path of every audio file -> path, both relative to the library
    audio: dict[str, str] = field(default_factory=dict)
    undescribed: list[Path] = field(default_factory=list)
    unreadable: dict[Path, str] = field(default_factory=dict)

    def unseen(self, folder: str) -> bool:
        """Whether folder may be there although it was not found."""
        path = Path(folder)
        return any(path.is_relative_to(p) for p in self.unreadable)


@dataclass
class Job:
    """An audio file to be read for its length, format and gain."""

    album: str
    track: str
    path: str
    stamp: str


def scan(
    con: sqlite3.Connection,
    library: Path,
    *,
    allow_missing: bool = False,
    jobs: int = 4,
    progress: Progress = lambda step, done, total: None,
    read: audio.Reader = audio.read,
) -> Result:
    """Bring the catalog up to date with the album.toml files of the library.

    Raises ScanRefused if so much is gone that the library is probably not complete.
    Files in the library are only read.
    """
    found = discover(library, progress)
    known = {row["id"]: row for row in con.execute("SELECT * FROM album")}
    result = Result(undescribed=[str(p) for p in found.undescribed])
    result.problems += [(str(p), reason) for p, reason in found.unreadable.items()]
    # Folders of which it is not known what is in their album.toml.
    unclear: set[str] = set()
    albums = read_albums(library, found, known, result, unclear, progress)
    gone = [
        row
        for row in known.values()
        if not row["gone"]
        and row["id"] not in albums
        and row["folder"] not in unclear
        and not found.unseen(row["folder"])
    ]
    if not allow_missing:
        check_gone(sum(not row["gone"] for row in known.values()), len(gone), library)
    with catalog.transaction(con):
        store(con, found, known, albums, gone, result)
    store_covers(con, library, albums, result, progress)
    read_streams(con, library, found, result, jobs, progress, read)
    return result


def discover(library: Path, progress: Progress) -> Discovery:
    found = Discovery()
    progress("looking for albums", 0, 0)

    def on_error(e: OSError) -> None:
        folder = Path(e.filename or library)
        found.unreadable[folder.relative_to(library)] = e.strerror or str(e)

    for folder, dirnames, filenames in library.walk(on_error=on_error):
        rel = folder.relative_to(library)
        dirnames[:] = sorted(d for d in dirnames if not is_skipped(d))
        if NAME in filenames and rel != Path():
            progress("looking for albums", len(found.albums), 0)
            try:
                found.albums[rel] = (folder / NAME).stat()
            except OSError as e:
                found.unreadable[rel] = e.strerror or str(e)
        music = [f for f in filenames if is_audio(f) and not is_skipped(f)]
        for name in music:
            path = (rel / name).as_posix()
            found.audio[nfc(path)] = path
        inside = any(p in found.albums for p in (rel, *rel.parents))
        if music and not inside and not found.unseen(str(rel)):
            found.undescribed.append(rel)
    return found


def read_albums(
    library: Path,
    found: Discovery,
    known: dict[str, sqlite3.Row],
    result: Result,
    unclear: set[str],
    progress: Progress,
) -> dict[str, tuple[Path, Album | None]]:
    """Return folder and content of the albums by id, None for an unchanged file."""
    by_folder = {row["folder"]: row for row in known.values() if not row["gone"]}
    albums: dict[str, tuple[Path, Album | None]] = {}
    for i, (folder, stat) in enumerate(found.albums.items()):
        if i % 50 == 0:
            progress(f"reading {NAME} files", i, len(found.albums))
        row = by_folder.get(folder.as_posix())
        album = None
        if row is not None and row["stamp"] == stamp(stat):
            album_id = row["id"]
        else:
            try:
                album = read_album(library / folder / NAME)
            except (AlbumFileError, OSError) as e:
                result.problems.append((str(folder), f"{NAME}: {e}"))
                unclear.add(folder.as_posix())
                continue
            album_id = album.id
        if album_id in albums:
            result.problems.append(
                (
                    str(folder),
                    f"{NAME} has the same id as the one in {albums[album_id][0]}; if "
                    f"this folder is a copy, delete its {NAME} and {UPDATE}",
                )
            )
            continue
        albums[album_id] = (folder, album)
    return albums


def check_gone(known: int, gone: int, library: Path) -> None:
    if gone > max(GONE_MIN, int(known * GONE_SHARE)):
        raise ScanRefused(gone, known, library)


def store(
    con: sqlite3.Connection,
    found: Discovery,
    known: dict[str, sqlite3.Row],
    albums: dict[str, tuple[Path, Album | None]],
    gone: list[sqlite3.Row],
    result: Result,
) -> None:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    result.albums = len(albums)
    for album_id, (folder, album) in albums.items():
        if album is not None:
            if album_id not in known:
                result.new += 1
            else:
                result.changed += 1
            store_album(con, folder, album, stamp(found.albums[folder]), now)
    con.executemany("UPDATE album SET gone = 1 WHERE id = ?", ([r["id"]] for r in gone))
    result.gone = len(gone)
    if result.new or result.changed:
        catalog.index_texts(con)
    mark_missing(con, found, albums, result)


def store_album(
    con: sqlite3.Connection, folder: Path, album: Album, file_stamp: str, now: str
) -> None:
    year = album.date[:4] if album.date and album.date[:4].isdecimal() else None
    values = {
        "id": album.id,
        "folder": folder.as_posix(),
        "title": album.title,
        "artist": names(album.artist),
        "artist_sort": catalog.sort_key(" ".join(album.artist)),
        "title_sort": catalog.sort_key(album.title),
        "date": album.date,
        "year": int(year) if year else None,
        "edition_date": album.edition_date,
        "genres": names(album.genres),
        "musicbrainz": album.musicbrainz,
        "cover": album.cover,
        "stamp": file_stamp,
        "added": now,
        "gone": 0,
    }
    updates = ", ".join(f"{c} = excluded.{c}" for c in values if c not in ("id", "added"))
    con.execute(
        f"INSERT INTO album ({', '.join(values)}) "
        f"VALUES ({', '.join('?' * len(values))}) "
        f"ON CONFLICT (id) DO UPDATE SET {updates}",
        list(values.values()),
    )
    store_tracks(con, album)
    genres = {g for t in [album, *album.tracks] for g in t.genres}
    artists = {n for t in [album, *album.tracks] for n in t.artist}
    for table, entries in (("album_genre", genres), ("album_name", artists)):
        con.execute(f"DELETE FROM {table} WHERE album = ?", [album.id])
        con.executemany(
            f"INSERT INTO {table} VALUES (?, ?)", ((album.id, e) for e in entries)
        )


def store_tracks(con: sqlite3.Connection, album: Album) -> None:
    """What was read from the audio files is kept as long as the file is the same."""
    old = {row["id"]: row for row in catalog.tracks(con, album.id)}
    con.execute("DELETE FROM track WHERE album = ?", [album.id])
    for position, t in enumerate(album.tracks, start=1):
        values = track_values(album.id, position, t)
        if (row := old.get(t.id)) and nfc(row["file"]) == nfc(t.file):
            for column in ("stamp", *AUDIO_COLUMNS):
                values[column] = row[column]
        con.execute(
            f"INSERT INTO track ({', '.join(values)}) "
            f"VALUES ({', '.join('?' * len(values))})",
            list(values.values()),
        )


def track_values(album: str, position: int, t: Track) -> dict[str, object]:
    return {
        "album": album,
        "id": t.id,
        "position": position,
        "file": t.file,
        "title": t.title,
        "disc": t.disc,
        "artist": names(t.artist),
        "composer": names(t.composer),
        "performer": names(t.performer),
        "conductor": names(t.conductor),
        "date": t.date,
        "genres": names(t.genres),
    }


def mark_missing(
    con: sqlite3.Connection,
    found: Discovery,
    albums: dict[str, tuple[Path, Album | None]],
    result: Result,
) -> None:
    changes: list[tuple[int, str, str]] = []
    for row in con.execute("SELECT album, id, file, missing FROM track").fetchall():
        if row["album"] not in albums:
            continue
        folder = albums[row["album"]][0]
        path = folder / row["file"]
        if found.unseen(path.as_posix()):
            continue
        missing = nfc(path.as_posix()) not in found.audio
        if missing:
            result.problems.append(
                (
                    str(folder),
                    f"{row['file']} is listed in {NAME} but not there; if you renamed "
                    f"it, {UPDATE}",
                )
            )
        if missing != bool(row["missing"]):
            changes.append((missing, row["album"], row["id"]))
    con.executemany("UPDATE track SET missing = ? WHERE album = ? AND id = ?", changes)


def store_covers(
    con: sqlite3.Connection,
    library: Path,
    albums: dict[str, tuple[Path, Album | None]],
    result: Result,
    progress: Progress,
) -> None:
    """Note which albums have a cover.

    Opening the files can take long. Nobody else can write during a transaction, so there
    is none until the files of a batch have been read.
    """
    done = 0
    for batch in batched(albums.items(), COVERS):
        progress("checking the covers", done, len(albums))
        changes: list[tuple[str | None, str]] = []
        for album_id, (folder, _) in batch:
            row = catalog.album(con, album_id)
            assert row is not None
            now = cover_stamp(con, library, folder, row, result)
            if now != row["cover_stamp"]:
                changes.append((now, album_id))
        if changes:
            with catalog.transaction(con):
                con.executemany("UPDATE album SET cover_stamp = ? WHERE id = ?", changes)
        done += len(batch)


def cover_stamp(
    con: sqlite3.Connection,
    library: Path,
    folder: Path,
    row: sqlite3.Row,
    result: Result,
) -> str | None:
    """The stamp of the cover of an album, None if there is no file for it. Without an
    image file, the picture in the first audio file is taken."""
    file: str | None = row["cover"] or catalog.first_file(con, row["id"])
    if not file:
        return None
    path = library / folder / file
    try:
        now = stamp(path.stat())
    except OSError as e:
        if row["cover"]:
            result.problems.append((str(folder), f"{file}: {e.strerror or e}"))
        return None
    if row["cover"]:
        return now
    # "-" and the stamp: no picture in this file, do not look again.
    nothing = f"-{now}"
    if row["cover_stamp"] in (now, nothing):
        return row["cover_stamp"]
    return now if has_embedded(path) else nothing


STREAM_COLUMNS = ("duration", "format", "bitrate", "sample_rate", "bit_depth")
GAIN_COLUMNS = ("track_gain", "track_peak", "album_gain", "album_peak")
AUDIO_COLUMNS = (*STREAM_COLUMNS, *GAIN_COLUMNS)


def read_streams(
    con: sqlite3.Connection,
    library: Path,
    found: Discovery,
    result: Result,
    jobs: int,
    progress: Progress,
    read: audio.Reader,
) -> None:
    """Read length, format and gain of the audio files that are new or changed."""
    rows = con.execute(
        "SELECT t.album, t.id, t.stamp, a.folder, t.file FROM track t "
        "JOIN album a ON a.id = t.album WHERE NOT a.gone AND NOT t.missing "
        "ORDER BY a.artist_sort, a.year, t.album, t.position"
    ).fetchall()

    def check(row: sqlite3.Row) -> Job | None:
        path = f"{row['folder']}/{row['file']}"
        path = found.audio.get(nfc(path), path)
        try:
            now = stamp((library / path).stat())
        except OSError:
            return None
        return Job(row["album"], row["id"], path, now) if now != row["stamp"] else None

    def load(job: Job) -> tuple[Job, audio.Audio | str]:
        try:
            return job, read(library / job.path)
        except (TagError, OSError) as e:
            return job, str(e)

    progress("checking the audio files", 0, len(rows))
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        wanted = [job for job in pool.map(check, rows) if job]
        done = 0
        for batch in batched(wanted, BATCH):
            progress("reading the audio files", done, len(wanted))
            loaded = list(pool.map(load, batch))
            with catalog.transaction(con):
                store_streams(con, loaded, result)
            done += len(batch)
    result.read = len(wanted)


def store_streams(
    con: sqlite3.Connection,
    loaded: Iterable[tuple[Job, audio.Audio | str]],
    result: Result,
) -> None:
    for job, found in loaded:
        if isinstance(found, str):
            # Without a stamp the file is read again next time, and reported again.
            values = [None] * (len(AUDIO_COLUMNS) + 1)
            result.problems.append((job.path, f"cannot be read: {found}"))
        else:
            gain = found.gain
            values = [
                job.stamp,
                *(getattr(found.stream, c) for c in STREAM_COLUMNS),
                *(gain.track, gain.track_peak, gain.album, gain.album_peak),
            ]
        con.execute(
            f"UPDATE track SET stamp = ?, {', '.join(f'{c} = ?' for c in AUDIO_COLUMNS)} "
            "WHERE album = ? AND id = ?",
            [*values, job.album, job.track],
        )


def stamp(stat: os.stat_result) -> str:
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def names(values: list[str]) -> str:
    return json.dumps(values, ensure_ascii=False)
