"""The web service: the media library as a REST API, and the pages that use it."""

import asyncio
import contextlib
import logging
import re
import sqlite3
import tempfile
import threading
import time as clock
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Awaitable,
    Callable,
    Generator,
    Iterable,
    Iterator,
)
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from importlib import metadata, resources
from itertools import chain
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi import Path as PathParameter
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.types import Receive, Scope, Send

from . import catalog, clips, stations
from .access import Access, Caller, Gate, UsedToken, allow, from_elsewhere
from .account_routes import account_routes
from .covers import SIZES, CoverError, icon, thumbnail
from .listen import Excerpt, NotPlayable, excerpt
from .playlist import START, Edge, Node, Playlist, PlaylistError
from .radio import Radio, Station
from .scan import Progress, Result, ScanRefused, scan
from .sender import ICY_EVERY, with_token
from .timeline import Play

log = logging.getLogger(__name__)

API = """The API of a radio station. A program needs a token that can edit, made on the
page /account/, and sends it as `Authorization: Bearer <token>`.

A playlist is a graph without circles. Its nodes are tracks, or other playlists that are
played from start to end. The `track` of a node is the id of the album, a slash, and the
id of the track. The edges lead from `start` through the nodes to `end`; where several
leave a node, chance chooses one by their weight, up to 1. The ids of the nodes are free
to choose within the playlist. An empty playlist has the one edge from `start` to `end`.
"""
SHOWN_PROBLEMS = 200
RANGE_RE = re.compile(r"bytes=(?=.*\d)(\d*)-(\d*)")
FOREVER = "private, max-age=31536000, immutable"
# hls.js hands the sound to the browser as a blob.
POLICY = (
    "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
    "frame-ancestors 'none'"
)
SHOWN_PLAYS = 10  # before and after the current one
MAX_ICON = 10_000_000  # bytes
MAX_CLIP = 500_000_000  # bytes
# For listeners: ten that were played, and some more, because files that were played once
# are not shown and the sound is behind the clock.
HEARD_PLAYS = 14
CHECK_EVERY = 10.0  # seconds between two checks of the listener of an MP3 stream

Sort = Literal["artist", "title", "year", "-year", "-added", "-plays"]
TrackSort = Literal["match", "artist", "title", "year", "-year", "-added", "-plays"]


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


class Status(BaseModel):
    version: str
    started: float  # Unix time
    time: float  # of the server, as Unix time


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


class UseItem(BaseModel):
    playlist: int
    name: str
    times: int  # how often the track is in it


class TrackItem(BaseModel):
    id: str
    title: str
    position: int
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
    track_gain: float | None
    missing: bool
    plays: int
    played: float | None  # when last, as Unix time
    played_on: str | None  # name of the channel
    playlists: list[UseItem]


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
    position: int  # on the album, from 1; 0 for a clip
    artist: list[str]
    duration: float | None
    track_gain: float | None  # dB
    album: AlbumItem


class UsedTrack(FoundTrack):
    """A track of a playlist or a channel, which keeps it when its file is gone."""

    missing: bool


class ListedTrack(FoundTrack):
    year: int | None  # its own, or that of the album
    playlists: list[UseItem]


class TrackPage(BaseModel):
    total: int
    items: list[ListedTrack]


class Count(BaseModel):
    name: str
    albums: int
    tracks: int


class Choices(BaseModel):
    genres: list[Count]
    decades: list[Count]


class Place(BaseModel):
    playlist: int
    node: str


class PlayItem(UsedTrack):
    places: list[Place]  # from the playlist of the channel to the one with the track
    start: float  # Unix time
    failed: bool
    clip: bool  # played once; it has no artist, and its album is empty


class ChannelItem(BaseModel):
    id: str
    name: str
    playlist: int
    parts: list[int]  # its playlist and all playlists in that
    icon: str | None  # address of the picture of its playlist
    covers: list[str]  # addresses of up to four, for when there is no icon
    open: bool  # also for people without an account
    listeners: int
    now: PlayItem | None
    hls: str  # addresses of the streams
    mp3: str


class AudienceItem(BaseModel):
    time: float  # Unix time
    listeners: int  # from then on


class Audience(BaseModel):
    end: float
    changes: list[AudienceItem]  # the first is the number at the start


class ChannelDetail(ChannelItem):
    time: float  # of the server, as Unix time
    plays: list[PlayItem]


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=stations.MAX_NAME),
]


class NodeItem(BaseModel):
    """Has either a track or a playlist."""

    id: str = Field(min_length=1, max_length=64)
    track: str = Field("", max_length=200)  # album id, slash, track id
    playlist: int | None = None


class EdgeItem(BaseModel):
    source: str
    target: str
    weight: float = 1.0


class PlaylistItem(BaseModel):
    id: int
    name: str
    tracks: int  # also those of the playlists in it
    duration: float  # of one round, on average
    shortest: float
    longest: float
    icon: str | None  # address of its own picture
    covers: list[str]  # addresses of up to four, for when there is no icon
    parts: list[int]  # itself and all playlists in it
    contains: list[int]  # those directly in it, in the order they are played
    on_air: bool  # by itself, not as a part of another one


class PlaylistDetail(BaseModel):
    id: int
    name: str
    changed: str  # names this version when it is saved again
    icon: str | None  # like the covers as in PlaylistItem
    covers: list[str]
    nodes: list[NodeItem]
    edges: list[EdgeItem]
    tracks: dict[str, UsedTrack]  # by album id, slash, track id
    playlists: list[PlaylistItem]  # those in it
    part_of: list[str]  # names of the playlists it is in


class NewPlaylist(BaseModel):
    name: Name


class ChangedPlaylist(BaseModel):
    name: Name
    changed: str  # of the version this one was made from
    nodes: list[NodeItem]
    edges: list[EdgeItem]


class Switch(BaseModel):
    on: bool


class Scanner:
    """Runs one scan at a time in a thread of its own and knows how it is going."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = ScanState()
        self.finished: Callable[[], None] = lambda: None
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
            self.finished()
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
ListenerId = Annotated[str, PathParameter(pattern=r"^[A-Za-z0-9-]{8,64}$")]


def create_app(settings: Settings) -> FastAPI:
    scanner = Scanner(settings)
    radio = Radio(settings.database, settings.library, scanner.start)
    scanner.finished = radio.refresh

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.data.mkdir(parents=True, exist_ok=True)
        catalog.connect(settings.database).close()
        app.state.started = clock.time()
        radio.start()
        if settings.scan_on_start:
            scanner.start()
        daily = settings.scan_at and asyncio.create_task(scanner.daily(settings.scan_at))
        yield
        if daily:
            daily.cancel()
        await asyncio.to_thread(radio.stop)

    gate = Gate(radio)
    app = FastAPI(
        title="cortege",
        description=API,
        lifespan=lifespan,
        openapi_url=None,
        dependencies=[Depends(gate)],
    )
    app.middleware("http")(secure)
    app.state.settings = settings
    app.state.radio = radio
    add_routes(app, settings, scanner)
    account_routes(app, settings.database)
    add_radio_routes(app, radio, gate)
    add_editor_routes(app, settings, radio)

    @app.get("/openapi.json", include_in_schema=False)
    def description() -> JSONResponse:
        return JSONResponse(app.openapi())

    pages = resources.files(__package__) / "web"
    app.mount("/", StaticFiles(directory=str(pages), html=True))
    return app


async def secure(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if from_elsewhere(request):
        response: Response = JSONResponse(
            {"detail": "this request comes from another web site"}, 403
        )
    else:
        response = await call_next(request)
    response.headers["Content-Security-Policy"] = POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Without this a browser may keep an old script next to a new page.
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def wanted(
    q: str = "",
    genre: str | None = None,
    artist: str | None = None,
    first_year: Annotated[int | None, Query(alias="from")] = None,
    last_year: Annotated[int | None, Query(alias="to")] = None,
) -> catalog.Filter:
    return catalog.Filter(q, genre, artist, first_year, last_year)


Wanted = Annotated[catalog.Filter, Depends(wanted)]


def add_routes(app: FastAPI, settings: Settings, scanner: Scanner) -> None:
    version = metadata.version("cortege")

    @app.get("/api/status")
    def status(request: Request) -> Status:
        started: float = request.app.state.started
        return Status(version=version, started=started, time=clock.time())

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
            genres=choice_items(catalog.genres(con)),
            decades=choice_items(catalog.decades(con)),
        )

    @app.get("/api/albums")
    def albums(
        con: Database,
        wanted: Wanted,
        sort: Sort = "artist",
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=0, le=500)] = 100,
    ) -> AlbumPage:
        total, rows = catalog.albums(con, wanted, sort, offset, limit)
        return AlbumPage(total=total, items=[album_item(r) for r in rows])

    @app.get("/api/albums/{album_id}")
    def album(con: Database, album_id: str) -> AlbumDetail:
        if (row := catalog.album(con, album_id)) is None:
            raise HTTPException(404, "no such album")
        tracks = catalog.tracks(con, album_id)
        uses = stations.uses(con, [stations.reference(album_id, t["id"]) for t in tracks])
        return album_detail(row, tracks, catalog.plays(con, album_id), uses)

    @app.get("/api/tracks")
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

    @app.get("/api/covers/{album_id}/{stamp}")
    @allow(Access.LISTENER)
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


def station(request: Request, channel: str) -> Station:
    radio: Radio = request.app.state.radio
    if (found := radio.stations.get(channel)) is None:
        raise HTTPException(404, "no such channel")
    return found


OnAir = Annotated[Station, Depends(station)]


def add_radio_routes(app: FastAPI, radio: Radio, gate: Gate) -> None:
    @app.get("/api/channels")
    @allow(Access.LISTENER)
    def channels(con: Database, caller: Caller) -> list[ChannelItem]:
        now = clock.time()
        return [
            channel_item(con, s, now)
            for s in radio.stations.values()
            if caller or s.channel.open
        ]

    @app.get("/api/channels/{channel}")
    @allow(Access.CHANNEL)
    def channel(con: Database, station: OnAir) -> ChannelDetail:
        """For listeners: the current track and the ones before it."""
        return channel_detail(con, station, HEARD_PLAYS, 0)

    @app.get("/api/channels/{channel}/program")
    def program(con: Database, station: OnAir) -> ChannelDetail:
        """For those who run the channel: also what comes next."""
        return channel_detail(con, station, SHOWN_PLAYS, SHOWN_PLAYS)

    @app.get("/api/channels/{channel}/audience")
    def audience(
        con: Database,
        station: OnAir,
        hours: Annotated[int, Query(ge=1, le=24 * 366)] = 24,
    ) -> Audience:
        end = clock.time()
        found = stations.audience(con, station.channel.id, end - hours * 3600, end)
        changes = [AudienceItem(time=t, listeners=n) for t, n in found]
        return Audience(end=end, changes=changes)

    @app.get("/api/playlists/{id}/icon/{stamp}")
    @allow(Access.LISTENER)
    def playlist_icon(con: Database, id: int, stamp: str) -> Response:
        if (png := stations.icon(con, id, stamp)) is None:
            raise HTTPException(404, "no such icon")
        return Response(png, media_type="image/png", headers={"Cache-Control": FOREVER})

    @app.put("/api/channels/{channel}/listeners/{listener}", status_code=204)
    @allow(Access.CHANNEL)
    def listens(station: OnAir, listener: ListenerId) -> None:
        station.seen(listener)

    @app.delete("/api/channels/{channel}/listeners/{listener}", status_code=204)
    @allow(Access.CHANNEL)
    def left(station: OnAir, listener: ListenerId) -> None:
        station.left(listener)

    @app.get("/live/{channel}.mp3")
    @allow(Access.STREAM)
    async def mp3(station: OnAir, request: Request) -> StreamingResponse:
        headers = {"Cache-Control": "no-store", "icy-name": station.channel.id}
        if request.headers.get("icy-metadata") == "1":
            headers["icy-metaint"] = str(ICY_EVERY)
            sound = station.mp3.with_titles()
        else:
            sound = (data async for _, data in station.mp3.listen())
        sound = while_allowed(sound, lambda: gate.lets_in(request))
        return StreamingResponse(sound, media_type="audio/mpeg", headers=headers)

    @app.get("/live/{channel}/index.m3u8")
    @allow(Access.STREAM)
    async def hls(station: OnAir, token: UsedToken) -> Response:
        if (text := await station.hls.playlist()) is None:
            raise HTTPException(503, "the channel has nothing to play")
        if token:
            text = with_token(text, token)
        return Response(
            text,
            media_type="application/vnd.apple.mpegurl",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/live/{channel}/{name}")
    @allow(Access.STREAM)
    def segment(station: OnAir, name: str) -> FileResponse:
        if (path := station.hls.file(name)) is None:
            raise HTTPException(404, "no such segment")
        return FileResponse(
            path, media_type="audio/mp4", headers={"Cache-Control": "max-age=60"}
        )


async def while_allowed(
    sound: AsyncGenerator[bytes], allowed: Callable[[], bool]
) -> AsyncIterator[bytes]:
    """End a stream when its listener is signed out or the account is locked."""
    check = clock.monotonic() + CHECK_EVERY
    async with contextlib.aclosing(sound) as chunks:
        async for data in chunks:
            if clock.monotonic() > check:
                if not await asyncio.to_thread(allowed):
                    return
                check = clock.monotonic() + CHECK_EVERY
            yield data


async def picture(request: Request) -> bytes:
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_ICON:
            raise HTTPException(413, "the picture is larger than 10 MB")
    return bytes(data)


PictureData = Annotated[bytes, Depends(picture)]


async def upload(request: Request) -> AsyncIterator[Path]:
    """The body as a file that is deleted after the request."""
    # Other web sites can make a browser send a form or plain text, but not this type.
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "the type has to be application/octet-stream")
    radio: Radio = request.app.state.radio
    size = 0
    with tempfile.NamedTemporaryFile(dir=radio.clips, suffix=".upload") as file:
        async for part in request.stream():
            size += len(part)
            if size > MAX_CLIP:
                raise HTTPException(413, "the file is larger than 500 MB")
            file.write(part)
        file.flush()
        yield Path(file.name)


Upload = Annotated[Path, Depends(upload)]


def add_editor_routes(app: FastAPI, settings: Settings, radio: Radio) -> None:
    @app.exception_handler(stations.StationError)
    def refused(_: Request, e: stations.StationError) -> JSONResponse:
        codes = {stations.NotFound: 404, stations.Conflict: 409}
        return JSONResponse({"detail": str(e)}, codes.get(type(e), 422))

    @app.exception_handler(NotPlayable)
    def not_playable(_: Request, error: NotPlayable) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @app.exception_handler(PlaylistError)
    def unplayable(_: Request, e: PlaylistError) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 422)

    @app.get("/api/playlists")
    def playlists(con: Database) -> list[PlaylistItem]:
        used = stations.channels(con)
        ids = [r["id"] for r in con.execute("SELECT id FROM playlist").fetchall()]
        items = [playlist_item(con, id, used) for id in ids]
        return sorted(items, key=lambda item: natural(item.name))

    @app.post("/api/playlists", status_code=201)
    def add_playlist(con: Database, new: NewPlaylist) -> PlaylistDetail:
        """Make an empty playlist, to be filled with PUT."""
        id = stations.save_playlist(con, new.name, stations.empty())
        return playlist_detail(con, id)

    @app.get("/api/playlists/{id}")
    def playlist(con: Database, id: int) -> PlaylistDetail:
        return playlist_detail(con, id)

    @app.put("/api/playlists/{id}")
    def change_playlist(con: Database, id: int, new: ChangedPlaylist) -> PlaylistDetail:
        """Save a new version with all nodes and edges. `changed` is that of the version
        it was made from; if there is a newer one, the answer is 409. A channel goes on
        with the new version after the current track."""
        graph = Playlist(
            [Node(n.id, n.track, n.playlist) for n in new.nodes],
            [Edge(e.source, e.target, e.weight) for e in new.edges],
        )
        stations.change_playlist(con, id, new.name, graph, new.changed)
        radio.update_now()
        return playlist_detail(con, id)

    @app.post("/api/playlists/{id}/copy", status_code=201)
    def copy_playlist(con: Database, id: int) -> PlaylistDetail:
        return playlist_detail(con, stations.copy_playlist(con, id))

    @app.delete("/api/playlists/{id}", status_code=204)
    def delete_playlist(con: Database, id: int) -> None:
        stations.delete_playlist(con, id)

    @app.put("/api/playlists/{id}/on-air", status_code=204)
    def set_on_air(con: Database, id: int, new: Switch) -> None:
        """Make the playlist a channel of its own, or stop that channel."""
        if new.on:
            stations.put_on_air(con, id)
        else:
            stations.take_off_air(con, id)
        radio.update_now()

    @app.put("/api/channels/{channel}/open", status_code=204)
    @allow(Access.ADMIN)
    def set_open(con: Database, channel: str, new: Switch) -> None:
        """Whether people without an account can listen."""
        stations.set_open(con, channel, new.on)
        radio.update_now()

    @app.put("/api/playlists/{id}/icon")
    def set_icon(con: Database, id: int, data: PictureData) -> PlaylistDetail:
        """Give the playlist a picture of its own. The body is the picture, in any usual
        format."""
        try:
            stations.set_icon(con, id, icon(data))
        except CoverError as e:
            raise HTTPException(422, str(e)) from e
        radio.update_now()
        return playlist_detail(con, id)

    @app.delete("/api/playlists/{id}/icon", status_code=204)
    def remove_icon(con: Database, id: int) -> None:
        """The playlist is shown with the covers of its tracks again."""
        stations.set_icon(con, id, None)
        radio.update_now()

    @app.post("/api/channels/{channel}/clips", status_code=201)
    def add_clip(con: Database, station: OnAir, file: Upload, name: Name) -> PlayItem:
        """Play a file once after the current track. The body is the file."""
        nothing = stations.Conflict("the channel has nothing to play")
        if station.timeline.at(clock.time()) is None:
            raise nothing
        try:
            clip = clips.add(con, radio.clips, file, name)
        except clips.ClipError as e:
            raise HTTPException(422, str(e)) from e
        if (play := station.timeline.insert(clip, clock.time())) is None:
            raise nothing
        radio.update_now()
        return play_items(con, station, [play])[0]

    @app.delete("/api/channels/{channel}/clips/{id}", status_code=204)
    def withdraw_clip(station: OnAir, id: int) -> None:
        if not station.timeline.withdraw(f"/{id}", clock.time()):
            raise stations.Conflict("it has begun already or begins in a moment")
        radio.update_now()

    @app.get("/api/albums/{album}/tracks/{track}/audio")
    def sound(con: Database, request: Request, album: str, track: str) -> Response:
        """A track on its own as WAV, with the volume it has in a channel."""
        return wav(request, excerpt(con, settings.library, [f"{album}/{track}"]))

    @app.get("/api/transition")
    def change(
        con: Database,
        request: Request,
        one: str,
        two: str,
        seconds: Annotated[float, Query(ge=1, le=60)] = 15,
    ) -> Response:
        """The change from one track to another as in a channel: the last seconds of the
        one and the first of the other, as WAV. A track is named as in a playlist."""
        return wav(request, excerpt(con, settings.library, [one, two], seconds))


def wav(request: Request, sound: Excerpt) -> Response:
    """The part of the file that the browser wants."""
    first, end, status = 0, sound.size, 200
    if found := RANGE_RE.fullmatch(request.headers.get("range", "")):
        begin, last = found.groups()
        first = int(begin) if begin else max(sound.size - int(last), 0)
        end = min(int(last) + 1, sound.size) if begin and last else sound.size
        status = 206
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
    if first >= end:
        headers["Content-Range"] = f"bytes */{sound.size}"
        return Response(status_code=416, headers=headers)
    if status == 206:
        headers["Content-Range"] = f"bytes {first}-{end - 1}/{sound.size}"
    headers["Content-Length"] = str(end - first)
    return Sound(sound.read(first, end), status, headers)


class Sound(StreamingResponse):
    """Stops the decoder as soon as the browser wants no more, which it does often."""

    def __init__(
        self, data: Generator[bytes], status: int, headers: dict[str, str]
    ) -> None:
        begin = next(data)  # raises NotPlayable while there is no response yet
        super().__init__(chain([begin], data), status, headers, "audio/wav")
        self._data = data

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._data.close()


def natural(name: str) -> list[tuple[int, str]]:
    """A key that sorts Part 2 before Part 10."""
    parts = re.split(r"([0-9]+)", name.casefold())
    return [(int(p), "") if i % 2 else (0, p) for i, p in enumerate(parts)]


def playlist_item(
    con: sqlite3.Connection, id: int, channels: list[stations.Channel]
) -> PlaylistItem:
    nested = stations.load_nested(con, id)
    tracks = nested.tracks()
    rows = stations.track_rows(con, tracks)
    length = nested.length({ref: r["duration"] or 0.0 for ref, r in rows.items()})
    row = con.execute(
        "SELECT name, icon_stamp FROM playlist WHERE id = ?", [id]
    ).fetchone()
    return PlaylistItem(
        id=id,
        name=row["name"],
        tracks=len(tracks),
        duration=length.average,
        shortest=length.shortest,
        longest=length.longest,
        icon=icon_address(id, row["icon_stamp"]),
        covers=first_covers(rows[ref] for ref in tracks if ref in rows),
        parts=sorted(nested.playlists),
        contains=nested.playlists[id].contained(),
        on_air=any(c.playlist == id for c in channels),
    )


def playlist_detail(con: sqlite3.Connection, id: int) -> PlaylistDetail:
    row = con.execute(
        "SELECT name, changed, graph FROM playlist WHERE id = ?", [id]
    ).fetchone()
    if row is None:
        raise stations.NotFound("there is no such playlist")
    graph = stations.from_json(row["graph"])
    nodes = graph.nodes.values()
    tracks = stations.track_rows(con, [n.track for n in nodes if n.track])
    inner = {n.playlist: None for n in nodes if n.playlist is not None}
    used = stations.channels(con)
    whole = playlist_item(con, id, used)
    return PlaylistDetail(
        id=id,
        name=row["name"],
        changed=row["changed"],
        icon=whole.icon,
        covers=whole.covers,
        nodes=[NodeItem(id=n.id, track=n.track, playlist=n.playlist) for n in nodes],
        edges=[
            EdgeItem(source=e.source, target=e.target, weight=e.weight)
            for source in (START, *graph.nodes)
            for e in graph.after(source)
        ],
        tracks={ref: used_track(t) for ref, t in tracks.items()},
        playlists=[playlist_item(con, part, used) for part in inner],
        part_of=stations.users(con, id),
    )


def channel_item(con: sqlite3.Connection, station: Station, now: float) -> ChannelItem:
    id = station.channel.id
    playing = play_items(con, station, station.timeline.around(now, 0, 0))
    return ChannelItem(
        id=id,
        name=station.channel.name,
        playlist=station.channel.playlist,
        parts=sorted(station.channel.parts),
        icon=icon_address(station.channel.playlist, station.channel.icon),
        covers=first_covers(station.timeline.tracks()),
        open=station.channel.open,
        listeners=station.listeners(),
        now=playing[0] if playing else None,
        hls=f"/live/{id}/index.m3u8",
        mp3=f"/live/{id}.mp3",
    )


def channel_detail(
    con: sqlite3.Connection, station: Station, before: int, after: int
) -> ChannelDetail:
    now = clock.time()
    return ChannelDetail(
        **channel_item(con, station, now).model_dump(),
        time=now,
        plays=play_items(con, station, station.timeline.around(now, before, after)),
    )


def play_items(
    con: sqlite3.Connection, station: Station, plays: list[Play]
) -> list[PlayItem]:
    found = {
        ref: used_track(row)
        for ref, row in stations.track_rows(con, [p.track for p in plays]).items()
    } | {p.track: found_clip(p) for p in plays if clips.is_clip(p.track)}
    return [
        PlayItem(
            **found[p.track].model_dump(exclude={"duration"}),
            duration=p.duration,
            places=[
                Place(playlist=id, node=node) for id, node in station.timeline.places(p)
            ],
            start=p.start,
            failed=p.failed,
            clip=clips.is_clip(p.track),
        )
        for p in plays
        if p.track in found
    ]


def found_clip(play: Play) -> UsedTrack:
    return UsedTrack(
        id=play.track[1:],
        title=play.label,
        position=0,
        artist=[],
        duration=play.duration,
        track_gain=play.gain,
        album=AlbumItem(id="", title="", artist=[], year=None, cover=None),
        missing=False,
    )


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


def album_item(row: sqlite3.Row) -> AlbumItem:
    return AlbumItem(
        id=row["id"],
        title=row["title"],
        artist=catalog.names(row["artist"]),
        year=row["year"],
        cover=cover_address(row["id"], row["cover_stamp"]),
    )


def choice_items(counts: dict[str, catalog.Count]) -> list[Count]:
    return [Count(name=n, albums=c.albums, tracks=c.tracks) for n, c in counts.items()]


def use_items(uses: list[stations.Use]) -> list[UseItem]:
    return [
        UseItem(playlist=u.playlist, name=u.name, times=u.times)
        for u in sorted(uses, key=lambda u: natural(u.name))
    ]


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
    }
    return TrackItem.model_validate(values)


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
        album=album,
    )


def used_track(row: sqlite3.Row) -> UsedTrack:
    """For the rows of track_rows(), which also have tracks that are gone."""
    missing = bool(row["missing"] or row["gone"])
    return UsedTrack(**found_track(row).model_dump(), missing=missing)
