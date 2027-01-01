"""The channels: what they play, who listens, and clips between the tracks."""

import sqlite3
import tempfile
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi import Path as PathParameter

from .. import clips, stations
from ..access import Access, Caller, allow
from ..radio import Station
from ..timeline import Play
from .dependencies import AppRadio, Database, OnAir
from .items import first_covers, icon_address, natural, used_track
from .models import (
    AlbumItem,
    Audience,
    AudienceItem,
    ChannelDetail,
    ChannelItem,
    Name,
    Place,
    PlayItem,
    Switch,
    UsedTrack,
)

SHOWN_PLAYS = 10  # before and after the current one
# For listeners: ten that were played, and some more, because files that were played once
# are not shown and the sound is behind the clock.
HEARD_PLAYS = 14
MAX_CLIP = 500_000_000  # bytes
LISTENER = r"^[A-Za-z0-9-]{8,64}$"
ListenerId = Annotated[str, PathParameter(pattern=LISTENER)]

router = APIRouter()


async def upload(request: Request, radio: AppRadio) -> AsyncIterator[Path]:
    """The body as a file that is deleted after the request."""
    # Other web sites can make a browser send a form or plain text, but not this type.
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "the type has to be application/octet-stream")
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


@router.get("/api/channels")
@allow(Access.LISTENER)
def channels(con: Database, radio: AppRadio, caller: Caller) -> list[ChannelItem]:
    now = time.time()
    found = [
        channel_item(con, s, now)
        for s in radio.stations.values()
        if caller or s.channel.open
    ]
    return sorted(found, key=lambda item: natural(item.name))


@router.get("/api/channels/{channel}")
@allow(Access.CHANNEL)
def channel(con: Database, station: OnAir) -> ChannelDetail:
    """For listeners: the current track and the ones before it."""
    return channel_detail(con, station, HEARD_PLAYS, 0)


@router.get("/api/channels/{channel}/program")
def program(con: Database, station: OnAir) -> ChannelDetail:
    """For those who run the channel: also what comes next."""
    return channel_detail(con, station, SHOWN_PLAYS, SHOWN_PLAYS)


@router.get("/api/channels/{channel}/audience")
def audience(
    con: Database,
    station: OnAir,
    hours: Annotated[int, Query(ge=1, le=24 * 366)] = 24,
) -> Audience:
    end = time.time()
    found = stations.audience(con, station.channel.id, end - hours * 3600, end)
    changes = [AudienceItem(time=t, listeners=n) for t, n in found]
    return Audience(end=end, changes=changes)


@router.put("/api/channels/{channel}/listeners/{listener}", status_code=204)
@allow(Access.CHANNEL)
def listens(station: OnAir, listener: ListenerId) -> None:
    station.seen(listener)


@router.delete("/api/channels/{channel}/listeners/{listener}", status_code=204)
@allow(Access.CHANNEL)
def left(station: OnAir, listener: ListenerId) -> None:
    station.left(listener)


@router.put("/api/channels/{channel}/open", status_code=204)
@allow(Access.ADMIN)
def set_open(con: Database, radio: AppRadio, channel: str, new: Switch) -> None:
    """Whether people without an account can listen."""
    stations.set_open(con, channel, new.on)
    radio.update_now()


@router.post("/api/channels/{channel}/clips", status_code=201)
def add_clip(
    con: Database, radio: AppRadio, station: OnAir, file: Upload, name: Name
) -> PlayItem:
    """Play a file once after the current track. The body is the file."""
    nothing = stations.Conflict("the channel has nothing to play")
    if station.timeline.at(time.time()) is None:
        raise nothing
    try:
        clip = clips.add(con, radio.clips, file, name)
    except clips.ClipError as e:
        raise HTTPException(422, str(e)) from e
    if (play := station.timeline.insert(clip, time.time())) is None:
        raise nothing
    radio.update_now()
    return play_items(con, station, [play])[0]


@router.delete("/api/channels/{channel}/clips/{id}", status_code=204)
def withdraw_clip(radio: AppRadio, station: OnAir, id: int) -> None:
    if not station.timeline.withdraw(f"/{id}", time.time()):
        raise stations.Conflict("it has begun already or begins in a moment")
    radio.update_now()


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
    now = time.time()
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
        silence=None,
        album=AlbumItem(id="", title="", artist=[], year=None, cover=None),
        missing=False,
    )
