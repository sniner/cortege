"""The web service: the media library as a REST API, and the pages that use it."""

import asyncio
import contextlib
import logging
import sqlite3
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import catalog
from .covers import SIZES, CoverError, thumbnail
from .scan import Progress, Result, ScanRefused, scan

log = logging.getLogger(__name__)

SHOWN_PROBLEMS = 200
FOREVER = "private, max-age=31536000, immutable"
POLICY = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"

Sort = Literal["artist", "title", "year", "-year", "-added"]


@dataclass(frozen=True)
class Settings:
    library: Path
    data: Path
    cache: Path
    scan_at: time | None = None  # local time of the daily scan
    scan_on_start: bool = True
    jobs: int = 4

    @property
    def database(self) -> Path:
        return self.data / catalog.NAME


class Problem(BaseModel):
    where: str
    what: str


class ScanState(BaseModel):
    running: bool = False
    step: str = ""
    done: int = 0
    total: int = 0
    finished: datetime | None = None
    error: str | None = None  # why the last scan changed nothing
    problem_count: int = 0
    problems: list[Problem] = []
    undescribed: list[str] = []  # folders with music but without album.toml


class LibraryInfo(BaseModel):
    albums: int
    artists: int
    tracks: int
    duration: float
    scan: ScanState


class AlbumItem(BaseModel):
    id: str
    title: str
    artist: list[str]
    year: int | None
    cover: str | None  # address of the picture, without the size


class AlbumPage(BaseModel):
    total: int
    items: list[AlbumItem]


class TrackItem(BaseModel):
    id: str
    title: str
    disc: int | None
    artist: list[str]
    composer: list[str]
    performer: list[str]
    conductor: list[str]
    date: str | None
    genres: list[str]
    duration: float | None
    format: str | None
    sample_rate: int | None
    bit_depth: int | None
    missing: bool


class AlbumDetail(AlbumItem):
    folder: str
    date: str | None
    edition_date: str | None
    genres: list[str]
    musicbrainz: str | None
    gone: bool
    duration: float
    tracks: list[TrackItem]


class FoundTrack(BaseModel):
    id: str
    title: str
    artist: list[str]
    duration: float | None
    album: AlbumItem


class TrackPage(BaseModel):
    total: int
    items: list[FoundTrack]


class Count(BaseModel):
    name: str
    albums: int


class Choices(BaseModel):
    genres: list[Count]
    decades: list[Count]


class Scanner:
    """Runs one scan at a time in a thread of its own and knows how it is going."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = ScanState()
        self._lock = threading.Lock()

    def start(self) -> bool:
        """Return False if a scan is running already."""
        with self._lock:
            if self.state.running:
                return False
            self.state = self.state.model_copy(
                update={"running": True, "step": "starting", "done": 0, "total": 0}
            )
        threading.Thread(target=self._run, name="scan", daemon=True).start()
        return True

    def _progress(self, step: str, done: int, total: int) -> None:
        self.state = self.state.model_copy(
            update={"step": step, "done": done, "total": total}
        )

    def _run(self) -> None:
        state = ScanState()
        try:
            result = self._scan(self._progress)
            log.info("%s", verdict(result))
            state.problem_count = len(result.problems)
            state.problems = [
                Problem(where=where, what=what)
                for where, what in result.problems[:SHOWN_PROBLEMS]
            ]
            state.undescribed = result.undescribed[:SHOWN_PROBLEMS]
        except (ScanRefused, OSError, sqlite3.Error, catalog.CatalogError) as e:
            log.error("scan stopped: %s", e)
            state.error = str(e)
        except BaseException as e:
            state.error = f"{type(e).__name__}: {e}"
            raise
        finally:
            state.finished = datetime.now().astimezone()
            self.state = state

    def _scan(self, progress: Progress) -> Result:
        with contextlib.closing(catalog.connect(self.settings.database)) as con:
            library, jobs = self.settings.library, self.settings.jobs
            return scan(con, library, jobs=jobs, progress=progress)

    async def daily(self, at: time) -> None:
        while True:
            await asyncio.sleep(seconds_until(at, datetime.now()))
            self.start()
            # Past the time in any case, even if the clock is set back a little.
            await asyncio.sleep(60)


def seconds_until(at: time, now: datetime) -> float:
    then = datetime.combine(now.date(), at)
    if then <= now:
        then += timedelta(days=1)
    return (then - now).total_seconds()


def verdict(result: Result) -> str:
    text = (
        f"{result.albums:,} albums: {result.new:,} new, {result.changed:,} changed, "
        f"{result.gone:,} gone; {result.read:,} audio files read"
    )
    if result.undescribed:
        text += (
            f"; {len(result.undescribed):,} folders with music have no album.toml yet, "
            "run `cortege describe`"
        )
    if result.problems:
        text += f"; {len(result.problems):,} problems"
    return text


def database(request: Request) -> Iterator[sqlite3.Connection]:
    settings: Settings = request.app.state.settings
    # The request may be handled in one thread and closed in another.
    con = catalog.connect(settings.database, any_thread=True)
    try:
        yield con
    finally:
        con.close()


Database = Annotated[sqlite3.Connection, Depends(database)]


def create_app(settings: Settings) -> FastAPI:
    scanner = Scanner(settings)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.data.mkdir(parents=True, exist_ok=True)
        catalog.connect(settings.database).close()
        if settings.scan_on_start:
            scanner.start()
        daily = settings.scan_at and asyncio.create_task(scanner.daily(settings.scan_at))
        yield
        if daily:
            daily.cancel()

    app = FastAPI(title="cortege", lifespan=lifespan, redoc_url=None, docs_url=None)
    app.middleware("http")(secure)
    app.state.settings = settings
    add_routes(app, settings, scanner)
    pages = resources.files(__package__) / "web"
    app.mount("/", StaticFiles(directory=str(pages), html=True))
    return app


async def secure(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Without this a browser may keep an old script next to a new page.
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def add_routes(app: FastAPI, settings: Settings, scanner: Scanner) -> None:
    @app.get("/api/library")
    def library(con: Database) -> LibraryInfo:
        t = catalog.totals(con)
        return LibraryInfo(
            albums=t.albums,
            artists=t.artists,
            tracks=t.tracks,
            duration=t.duration,
            scan=scanner.state,
        )

    @app.post("/api/library/scan", status_code=202)
    def start_scan() -> ScanState:
        scanner.start()
        return scanner.state

    @app.get("/api/choices")
    def choices(con: Database) -> Choices:
        return Choices(
            genres=[Count(name=n, albums=c) for n, c in catalog.genres(con)],
            decades=[Count(name=str(d), albums=c) for d, c in catalog.decades(con)],
        )

    @app.get("/api/albums")
    def albums(
        con: Database,
        q: str = "",
        genre: str | None = None,
        artist: str | None = None,
        first_year: Annotated[int | None, Query(alias="from")] = None,
        last_year: Annotated[int | None, Query(alias="to")] = None,
        sort: Sort = "artist",
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> AlbumPage:
        wanted = catalog.Filter(q, genre, artist, first_year, last_year)
        total, rows = catalog.albums(con, wanted, sort, offset, limit)
        return AlbumPage(total=total, items=[album_item(r) for r in rows])

    @app.get("/api/albums/{album_id}")
    def album(con: Database, album_id: str) -> AlbumDetail:
        if (row := catalog.album(con, album_id)) is None:
            raise HTTPException(404, "no such album")
        return album_detail(row, catalog.tracks(con, album_id))

    @app.get("/api/tracks")
    def tracks(
        con: Database,
        q: str,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
    ) -> TrackPage:
        total, rows = catalog.find_tracks(con, q, limit)
        return TrackPage(total=total, items=[found_track(r) for r in rows])

    @app.get("/api/covers/{album_id}/{stamp}")
    def cover(con: Database, album_id: str, stamp: str, size: int = 320) -> FileResponse:
        if size not in SIZES:
            raise HTTPException(
                400, f"size has to be one of {', '.join(map(str, SIZES))}"
            )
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


def has_cover(stamp: str | None) -> bool:
    return stamp is not None and not stamp.startswith("-")


def cover_address(album_id: str, stamp: str | None) -> str | None:
    return f"/api/covers/{album_id}/{stamp}" if has_cover(stamp) else None


def album_item(row: sqlite3.Row) -> AlbumItem:
    return AlbumItem(
        id=row["id"],
        title=row["title"],
        artist=catalog.names(row["artist"]),
        year=row["year"],
        cover=cover_address(row["id"], row["cover_stamp"]),
    )


def album_detail(row: sqlite3.Row, tracks: list[sqlite3.Row]) -> AlbumDetail:
    return AlbumDetail(
        **album_item(row).model_dump(),
        folder=row["folder"],
        date=row["date"],
        edition_date=row["edition_date"],
        genres=catalog.names(row["genres"]),
        musicbrainz=row["musicbrainz"],
        gone=row["gone"],
        duration=sum(t["duration"] or 0 for t in tracks if not t["missing"]),
        tracks=[track_item(t) for t in tracks],
    )


def track_item(row: sqlite3.Row) -> TrackItem:
    lists = ("artist", "composer", "performer", "conductor", "genres")
    values = {k: row[k] for k in TrackItem.model_fields}
    return TrackItem.model_validate(values | {k: catalog.names(row[k]) for k in lists})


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
        artist=catalog.names(row["artist"]) or album.artist,
        duration=row["duration"],
        album=album,
    )
