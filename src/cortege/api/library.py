"""The media library: albums, tracks and their covers."""

import logging
import sqlite3
import time
from importlib import metadata
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from .. import catalog, stations
from ..access import Access, allow
from ..covers import SIZES, CoverError, thumbnail
from ..scanner import Scanner, ScanState
from .dependencies import AppMeter, AppScanner, AppSettings, Database
from .items import FOREVER, cover_address, found_track, has_cover, silence, use_items
from .models import (
    AlbumDetail,
    AlbumItem,
    AlbumPage,
    Choices,
    Count,
    LibraryInfo,
    ListedTrack,
    Status,
    TrackItem,
    TrackPage,
)

VERSION = metadata.version("cortege")
Sort = Literal["artist", "title", "year", "-year", "-added", "-plays"]
TrackSort = Literal["match", "artist", "title", "year", "-year", "-added", "-plays"]

log = logging.getLogger(__name__)
router = APIRouter()


def wanted(
    q: str = "",
    genre: str | None = None,
    artist: str | None = None,
    first_year: Annotated[int | None, Query(alias="from")] = None,
    last_year: Annotated[int | None, Query(alias="to")] = None,
) -> catalog.Filter:
    return catalog.Filter(q, genre, artist, first_year, last_year)


Wanted = Annotated[catalog.Filter, Depends(wanted)]


@router.get("/api/status")
def status(request: Request) -> Status:
    started: float = request.app.state.started
    return Status(version=VERSION, started=started, time=time.time())


@router.get("/api/library")
def library(con: Database, scanner: AppScanner, meter: AppMeter) -> LibraryInfo:
    t = catalog.totals(con)
    return LibraryInfo(
        albums=t.albums,
        artists=t.artists,
        tracks=t.tracks,
        duration=t.duration,
        scan=scanner.state,
        read_only=scanner.read_only,
        measuring=meter.state,
    )


@router.post("/api/library/scan", status_code=202)
def start_scan(scanner: AppScanner) -> ScanState:
    scanner.start()
    return scanner.state


@router.post("/api/library/scan/allow-missing", status_code=202)
@allow(Access.ADMIN)
def scan_without_missing(scanner: AppScanner) -> ScanState:
    """Read the library even if many albums are gone from it."""
    return started(scanner, scanner.start(allow_missing=True))


@router.post("/api/library/update", status_code=202)
@allow(Access.ADMIN)
def update(scanner: AppScanner) -> ScanState:
    """Enter new and renamed files in the album.toml files, then read the library."""
    if scanner.read_only:
        raise HTTPException(
            409, f"cortege cannot write into the library: {scanner.read_only}"
        )
    return started(scanner, scanner.start(update=True))


def started(scanner: Scanner, done: bool) -> ScanState:
    if not done:
        raise HTTPException(409, "the library is being read, try again after that")
    return scanner.state


@router.get("/api/choices")
def choices(con: Database) -> Choices:
    return Choices(
        genres=choice_items(catalog.genres(con)),
        decades=choice_items(catalog.decades(con)),
    )


@router.get("/api/albums")
def albums(
    con: Database,
    wanted: Wanted,
    sort: Sort = "artist",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=0, le=500)] = 100,
) -> AlbumPage:
    total, rows = catalog.albums(con, wanted, sort, offset, limit)
    return AlbumPage(total=total, items=[album_item(r) for r in rows])


@router.get("/api/albums/{album_id}")
def album(con: Database, album_id: str) -> AlbumDetail:
    if (row := catalog.album(con, album_id)) is None:
        raise HTTPException(404, "no such album")
    tracks = catalog.tracks(con, album_id)
    uses = stations.uses(con, [stations.reference(album_id, t["id"]) for t in tracks])
    return album_detail(row, tracks, catalog.plays(con, album_id), uses)


@router.get("/api/tracks")
def tracks(
    con: Database,
    wanted: Wanted,
    sort: TrackSort | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=0, le=500)] = 50,
) -> TrackPage:
    """Find tracks by the beginnings of words in title, artist and album. Without
    sort, the best matches are first."""
    total, rows = catalog.find_tracks(con, wanted, sort, offset, limit)
    refs = [stations.reference(r["album"], r["id"]) for r in rows]
    uses = stations.uses(con, refs)
    items = [
        ListedTrack(
            **found_track(row).model_dump(),
            year=row["year"],
            playlists=use_items(uses.get(ref, [])),
        )
        for ref, row in zip(refs, rows, strict=True)
    ]
    return TrackPage(total=total, items=items)


@router.get("/api/covers/{album_id}/{stamp}")
@allow(Access.LISTENER)
def cover(
    con: Database, settings: AppSettings, album_id: str, stamp: str, size: int = 320
) -> FileResponse:
    if size not in SIZES:
        raise HTTPException(400, f"size has to be one of {', '.join(map(str, SIZES))}")
    row = catalog.album(con, album_id)
    if row is None or row["cover_stamp"] != stamp or not has_cover(stamp):
        raise HTTPException(404, "no such cover")
    file = row["cover"] or catalog.first_file(con, album_id)
    source = settings.library / row["folder"] / (file or "")
    # The path comes from album.toml and must not lead out of the library.
    if not source.resolve().is_relative_to(settings.library.resolve()):
        raise HTTPException(404, "the cover is not in the library")
    try:
        path = thumbnail(source, f"{album_id}-{stamp}", size, settings.cache)
    except (CoverError, OSError) as e:
        log.warning("%s: no cover: %s", row["folder"], e)
        raise HTTPException(404, "the cover cannot be read") from e
    return FileResponse(path, headers={"Cache-Control": FOREVER})


def album_item(row: sqlite3.Row) -> AlbumItem:
    return AlbumItem(
        id=row["id"],
        title=row["title"],
        artist=catalog.names(row["artist"]),
        year=row["year"],
        cover=cover_address(row["id"], row["cover_stamp"]),
    )


def album_detail(
    row: sqlite3.Row,
    tracks: list[sqlite3.Row],
    plays: dict[str, sqlite3.Row],
    uses: dict[str, list[stations.Use]],
) -> AlbumDetail:
    return AlbumDetail(
        **album_item(row).model_dump(),
        folder=row["folder"],
        date=row["date"],
        edition_date=row["edition_date"],
        genres=catalog.names(row["genres"]),
        musicbrainz=row["musicbrainz"],
        gone=row["gone"],
        duration=sum(t["duration"] or 0 for t in tracks if not t["missing"]),
        tracks=[
            track_item(
                t,
                plays.get(t["id"]),
                uses.get(stations.reference(t["album"], t["id"]), []),
            )
            for t in tracks
        ],
    )


def track_item(
    row: sqlite3.Row, played: sqlite3.Row | None, uses: list[stations.Use]
) -> TrackItem:
    lists = ("artist", "composer", "performer", "conductor", "genres")
    values = {k: row[k] for k in TrackItem.model_fields if k in row.keys()}  # noqa: SIM118
    values |= {k: catalog.names(row[k]) for k in lists}
    values |= {
        "plays": played["count"] if played else 0,
        "played": played["start"] if played else None,
        "played_on": played["channel"] if played else None,
        "playlists": use_items(uses),
        "silence": silence(row),
    }
    return TrackItem.model_validate(values)


def choice_items(counts: dict[str, catalog.Count]) -> list[Count]:
    return [Count(name=n, albums=c.albums, tracks=c.tracks) for n, c in counts.items()]
