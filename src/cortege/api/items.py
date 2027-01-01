"""Filling the models that several parts of the API have in common."""

import re
import sqlite3
from collections.abc import Iterable

from .. import catalog, stations
from ..levels import stored
from .models import AlbumItem, FoundTrack, Silence, UsedTrack, UseItem

# For the pictures: their addresses change with them.
FOREVER = "private, max-age=31536000, immutable"


def natural(name: str) -> list[tuple[int, str]]:
    """A key that sorts Part 2 before Part 10, and Ü like U."""
    parts = re.split(r"([0-9]+)", catalog.plain(name))
    return [(int(p), "") if i % 2 else (0, p) for i, p in enumerate(parts)]


def has_cover(stamp: str | None) -> bool:
    return stamp is not None and not stamp.startswith("-")


def cover_address(album_id: str, stamp: str | None) -> str | None:
    return f"/api/covers/{album_id}/{stamp}" if has_cover(stamp) else None


def icon_address(playlist: int, stamp: str | None) -> str | None:
    return f"/api/playlists/{playlist}/icon/{stamp}" if stamp else None


def first_covers(tracks: Iterable[sqlite3.Row]) -> list[str]:
    """The first four different covers of some tracks, as track_rows() has them."""
    addresses = (cover_address(t["album"], t["cover_stamp"]) for t in tracks)
    return list(dict.fromkeys(a for a in addresses if a))[:4]


def use_items(uses: list[stations.Use]) -> list[UseItem]:
    return [
        UseItem(playlist=u.playlist, name=u.name, times=u.times)
        for u in sorted(uses, key=lambda u: natural(u.name))
    ]


def found_track(row: sqlite3.Row) -> FoundTrack:
    album = AlbumItem(
        id=row["album"],
        title=row["album_title"],
        artist=catalog.names(row["album_artist"]),
        year=row["album_year"],
        cover=cover_address(row["album"], row["cover_stamp"]),
    )
    return FoundTrack(
        id=row["id"],
        title=row["title"],
        position=row["position"],
        artist=catalog.names(row["artist"]) or album.artist,
        duration=row["duration"],
        track_gain=row["track_gain"],
        silence=silence(row),
        album=album,
    )


def used_track(row: sqlite3.Row) -> UsedTrack:
    """For the rows of track_rows(), which also have tracks that are gone."""
    missing = bool(row["missing"] or row["gone"])
    return UsedTrack(**found_track(row).model_dump(), missing=missing)


def silence(row: sqlite3.Row) -> Silence | None:
    levels = stored(row) if row["silence"] else None
    found = levels and levels.silence
    return Silence(start=found.start, length=found.length) if found else None
