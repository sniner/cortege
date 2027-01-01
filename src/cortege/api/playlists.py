"""The playlists, and which of them are on air."""

import sqlite3
from dataclasses import asdict
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .. import backup, stations
from ..access import Access, allow
from ..covers import CoverError, icon
from ..playlist import START, Edge, Node, Playlist
from .dependencies import AppRadio, Database
from .items import FOREVER, first_covers, icon_address, natural, used_track
from .models import (
    BlendChoice,
    ChangedNotes,
    ChangedPlaylist,
    EdgeItem,
    ImportResult,
    NewPlaylist,
    NodeItem,
    PlaylistDetail,
    PlaylistItem,
    Switch,
)

MAX_ICON = 10_000_000  # bytes

router = APIRouter()


async def picture(request: Request) -> bytes:
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_ICON:
            raise HTTPException(413, "the picture is larger than 10 MB")
    return bytes(data)


PictureData = Annotated[bytes, Depends(picture)]


@router.get("/api/playlists")
def playlists(con: Database) -> list[PlaylistItem]:
    used = stations.channels(con)
    items = [playlist_item(con, p, used) for p in stations.playlists(con)]
    return sorted(items, key=lambda item: natural(item.name))


@router.post("/api/playlists", status_code=201)
def add_playlist(con: Database, new: NewPlaylist) -> PlaylistDetail:
    """Make an empty playlist, to be filled with PUT."""
    id = stations.save_playlist(con, new.name, stations.empty())
    return playlist_detail(con, id)


# Before the routes with {id}, which would take "export" for one.
@router.get("/api/playlists/export")
def export_playlists(con: Database, id: int | None = None) -> Response:
    """A text file with the playlist and those in it, or with all playlists."""
    if id is None:
        stored = sorted(stations.playlists(con), key=lambda p: natural(p.name))
        name = f"cortege-playlists-{date.today()}"
        made = backup.save(con, [p.id for p in stored])
    else:
        name = stations.playlist(con, id).name
        made = backup.save(con, [id])
    file = quote(f"{name.replace('/', '_')}.json", safe="")
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{file}"}
    return Response(backup.to_text(made), media_type="application/json", headers=headers)


@router.post("/api/playlists/import")
def import_playlists(
    con: Database,
    radio: AppRadio,
    file: backup.Backup,
    existing: backup.Existing | None = None,
) -> ImportResult:
    """Store the playlists of an exported file, all of them or none. A playlist that is
    there already, but not as in the file, is replaced, or with `copy` the one from the file
    gets another name. Without `existing` nothing is stored, and the answer says what
    `replace` would do."""
    done = backup.restore(con, file, existing)
    if existing is not None:
        radio.update_now()
    return ImportResult(**asdict(done))


@router.get("/api/playlists/{id}")
def playlist(con: Database, id: int) -> PlaylistDetail:
    return playlist_detail(con, id)


@router.put("/api/playlists/{id}")
def change_playlist(
    con: Database, radio: AppRadio, id: int, new: ChangedPlaylist
) -> PlaylistDetail:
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


@router.post("/api/playlists/{id}/copy", status_code=201)
def copy_playlist(con: Database, id: int) -> PlaylistDetail:
    return playlist_detail(con, stations.copy_playlist(con, id))


@router.delete("/api/playlists/{id}", status_code=204)
def delete_playlist(con: Database, id: int) -> None:
    stations.delete_playlist(con, id)


@router.put("/api/playlists/{id}/on-air", status_code=204)
def set_on_air(con: Database, radio: AppRadio, id: int, new: Switch) -> None:
    """Make the playlist a channel of its own, or stop that channel."""
    if new.on:
        stations.put_on_air(con, id)
    else:
        stations.take_off_air(con, id)
    radio.update_now()


@router.put("/api/playlists/{id}/blend", status_code=204)
def set_blend(con: Database, radio: AppRadio, id: int, new: BlendChoice) -> None:
    """Choose how early the next track begins: while the current one is still fairly
    loud (tight), when it has faded away (normal, loose), or after the end of its file
    (off). For playlists inside another one, that of the outer one counts."""
    stations.set_blend(con, id, new.blend)
    radio.update_now()


@router.put("/api/playlists/{id}/notes")
def set_notes(con: Database, id: int, new: ChangedNotes) -> PlaylistDetail:
    """Write down what the playlist is for, what belongs in it and what does not. This
    replaces all of the notes. `before` are the notes as they were read; if they have been
    changed since, the answer is 409."""
    stations.set_notes(con, id, new.notes, new.before)
    return playlist_detail(con, id)


@router.get("/api/playlists/{id}/icon/{stamp}")
@allow(Access.LISTENER)
def playlist_icon(con: Database, id: int, stamp: str) -> Response:
    if (png := stations.icon(con, id, stamp)) is None:
        raise HTTPException(404, "no such icon")
    return Response(png, media_type="image/png", headers={"Cache-Control": FOREVER})


@router.put("/api/playlists/{id}/icon")
def set_icon(
    con: Database, radio: AppRadio, id: int, data: PictureData
) -> PlaylistDetail:
    """Give the playlist a picture of its own. The body is the picture, in any usual
    format."""
    try:
        stations.set_icon(con, id, icon(data))
    except CoverError as e:
        raise HTTPException(422, str(e)) from e
    radio.update_now()
    return playlist_detail(con, id)


@router.delete("/api/playlists/{id}/icon", status_code=204)
def remove_icon(con: Database, radio: AppRadio, id: int) -> None:
    """The playlist is shown with the covers of its tracks again."""
    stations.set_icon(con, id, None)
    radio.update_now()


def playlist_item(
    con: sqlite3.Connection,
    playlist: stations.StoredPlaylist,
    channels: list[stations.Channel],
) -> PlaylistItem:
    id = playlist.id
    nested = stations.load_nested(con, id)
    tracks = nested.tracks()
    rows = stations.track_rows(con, tracks)
    length = nested.length({ref: r["duration"] or 0.0 for ref, r in rows.items()})
    return PlaylistItem(
        id=id,
        name=playlist.name,
        tracks=len(tracks),
        duration=length.average,
        shortest=length.shortest,
        longest=length.longest,
        icon=icon_address(id, playlist.icon),
        covers=first_covers(rows[ref] for ref in tracks if ref in rows),
        parts=sorted(nested.playlists),
        contains=nested.playlists[id].contained(),
        on_air=any(c.playlist == id for c in channels),
        notes=playlist.notes,
    )


def playlist_detail(con: sqlite3.Connection, id: int) -> PlaylistDetail:
    playlist = stations.playlist(con, id)
    graph = stations.from_json(playlist.graph)
    nodes = graph.nodes.values()
    tracks = stations.track_rows(con, [n.track for n in nodes if n.track])
    inner = {n.playlist: None for n in nodes if n.playlist is not None}
    used = stations.channels(con)
    whole = playlist_item(con, playlist, used)
    return PlaylistDetail(
        id=id,
        name=playlist.name,
        changed=playlist.changed,
        icon=whole.icon,
        covers=whole.covers,
        blend=playlist.blend,
        notes=playlist.notes,
        nodes=[NodeItem(id=n.id, track=n.track, playlist=n.playlist) for n in nodes],
        edges=[
            EdgeItem(source=e.source, target=e.target, weight=e.weight)
            for source in (START, *graph.nodes)
            for e in graph.after(source)
        ],
        tracks={ref: used_track(t) for ref, t in tracks.items()},
        playlists=[
            playlist_item(con, stations.playlist(con, part), used) for part in inner
        ],
        part_of=stations.users(con, id),
    )
