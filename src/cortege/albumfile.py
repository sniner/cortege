"""album.toml, the file that describes an album and its tracks."""

import os
import tempfile
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AoT, Table

NAME = "album.toml"
FORMAT = 1
HEADER = "Do not change the ids: playlists refer to them."


class AlbumFileError(Exception):
    """An album.toml that cannot be used; the message says why."""


@dataclass
class Track:
    """What is None or empty applies as given for the album."""

    id: str
    file: str  # relative to the album folder, with forward slashes
    title: str
    disc: int | None = None
    artist: list[str] = field(default_factory=list)
    composer: list[str] = field(default_factory=list)
    performer: list[str] = field(default_factory=list)
    conductor: list[str] = field(default_factory=list)
    date: str | None = None
    genres: list[str] = field(default_factory=list)


@dataclass
class Album:
    id: str
    title: str
    artist: list[str]
    date: str | None = None  # when the music was first released
    edition_date: str | None = None  # when this edition was, if later
    genres: list[str] = field(default_factory=list)
    cover: str | None = None
    musicbrainz: str | None = None
    tracks: list[Track] = field(default_factory=list)


# The fields in the order they are written, tracks aside.
ALBUM_FIELDS = (
    "id",
    "title",
    "artist",
    "date",
    "edition_date",
    "genres",
    "cover",
    "musicbrainz",
)
TRACK_FIELDS = (
    "id",
    "file",
    "title",
    "disc",
    "artist",
    "composer",
    "performer",
    "conductor",
    "date",
    "genres",
)
# A single name is written as a string, several as a list.
NAMES = ("artist", "composer", "performer", "conductor")


class AlbumFile:
    """An album.toml that can be changed without losing what else is in it.

    Comments, unknown keys and the layout stay as they are; save() touches only
    the values that differ from those in album.
    """

    def __init__(self, album: Album) -> None:
        self.album = album
        self._document = tomlkit.document()
        self._document.add(tomlkit.comment(HEADER))
        self._document.add("format", tomlkit.item(FORMAT))

    @classmethod
    def read(cls, path: Path) -> "AlbumFile":
        """Raises AlbumFileError for a file with errors in it; OSError is left to
        the caller."""
        try:
            document = tomlkit.parse(path.read_text(encoding="utf-8"))
        except (TOMLKitError, UnicodeDecodeError) as e:
            raise AlbumFileError(f"not a valid TOML file: {e}") from e
        self = cls(parse(document.unwrap()))
        self._document = document
        return self

    def text(self) -> str:
        """The content of the file with the current values of album."""
        update(self._document, self.album, ALBUM_FIELDS)
        tables = self._document.get("tracks")
        if not isinstance(tables, AoT):
            self._document.add(tomlkit.nl())
            tables = tomlkit.aot()
            self._document.append("tracks", tables)
        by_id = {str(t["id"]): t for t in tables}
        wanted = {t.id for t in self.album.tracks}
        for i in reversed(range(len(tables))):
            if str(tables[i]["id"]) not in wanted:
                del tables[i]
        for track in self.album.tracks:
            if (table := by_id.get(track.id)) is None:
                table = tomlkit.table()
                update(table, track, TRACK_FIELDS)
                tables.append(table)
            else:
                update(table, track, TRACK_FIELDS)
        return tomlkit.dumps(self._document)

    def save(self, path: Path) -> None:
        """Replace path in one step, so a reader never sees half a file."""
        text = self.text()
        fd, name = tempfile.mkstemp(prefix=f".{NAME}.", dir=path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            # mkstemp makes the file readable for its owner only.
            mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
            temporary.chmod(mode)
            temporary.replace(path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise


def read_album(path: Path) -> Album:
    """Read an album.toml that is not to be changed, much faster than AlbumFile.read.

    Raises AlbumFileError for a file with errors in it; OSError is left to the caller.
    """
    try:
        return parse(tomllib.loads(path.read_text(encoding="utf-8")))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise AlbumFileError(f"not a valid TOML file: {e}") from e


def update(
    table: tomlkit.TOMLDocument | Table,
    source: Album | Track,
    fields: tuple[str, ...],
) -> None:
    for key in fields:
        value = getattr(source, key)
        if value is None or value == []:
            if key in table:
                del table[key]
        elif key not in table or not same(table[key], value):
            single = key in NAMES and len(value) == 1
            table[key] = value[0] if single else value


def same(written: object, value: str | int | list[str]) -> bool:
    """Whether what is written in the file reads as value: a single name may be a
    text or a list, a year a number or a text."""
    if isinstance(value, list):
        return value == (written if isinstance(written, list) else [written])
    return str(written) == str(value)


def parse(data: Mapping[str, object]) -> Album:
    if (version := data.get("format")) != FORMAT:
        if isinstance(version, int) and version > FORMAT:
            raise AlbumFileError(f"format {version} needs a newer cortege")
        raise AlbumFileError(f"'format = {FORMAT}' is missing")
    entries = data.get("tracks", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise AlbumFileError("'tracks' has to be written as [[tracks]]")
    tracks = [parse_track(e, i) for i, e in enumerate(entries, start=1)]
    for what in ("id", "file"):
        seen: set[str] = set()
        for value in (getattr(t, what) for t in tracks):
            if value in seen:
                raise AlbumFileError(f"two tracks have the {what} {value!r}")
            seen.add(value)
    get = Fields(data, "the album")
    id = get.text("id")
    if "/" in id:  # it separates the album from the track in a playlist
        raise AlbumFileError("the album: 'id' must not contain a slash")
    return Album(
        id=id,
        title=get.text("title"),
        artist=get.names("artist"),
        date=get.optional("date"),
        edition_date=get.optional("edition_date"),
        genres=get.names("genres"),
        cover=get.optional("cover"),
        musicbrainz=get.optional("musicbrainz"),
        tracks=tracks,
    )


def parse_track(data: Mapping[str, object], position: int) -> Track:
    get = Fields(data, f"track {position}")
    disc = data.get("disc")
    if disc is not None and (not isinstance(disc, int) or isinstance(disc, bool)):
        raise AlbumFileError(f"track {position}: 'disc' has to be a number")
    return Track(
        id=get.text("id"),
        file=get.text("file"),
        title=get.text("title"),
        disc=disc,
        artist=get.names("artist"),
        composer=get.names("composer"),
        performer=get.names("performer"),
        conductor=get.names("conductor"),
        date=get.optional("date"),
        genres=get.names("genres"),
    )


@dataclass(frozen=True)
class Fields:
    data: Mapping[str, object]
    where: str

    def optional(self, key: str) -> str | None:
        value = self.data.get(key)
        # A date or a year may be written without quotes.
        if value is None or isinstance(value, list | dict | bool):
            if value is None:
                return None
            raise AlbumFileError(f"{self.where}: {key!r} has to be a text")
        return str(value)

    def text(self, key: str) -> str:
        if not (value := self.optional(key)):
            raise AlbumFileError(f"{self.where}: {key!r} is missing")
        return value

    def names(self, key: str) -> list[str]:
        value = self.data.get(key, [])
        if isinstance(value, str):
            return [value]
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return value
        raise AlbumFileError(f"{self.where}: {key!r} has to be a text or a list of texts")
