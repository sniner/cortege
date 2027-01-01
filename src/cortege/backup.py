"""Playlists as a text file, and back into the same library.

Each track is on a line of its own, in the order of playing, so that a comparison of two
files shows what has changed. The names of the artist, the title and the album are there for
the reader; what counts is the id of the track.
"""

import base64
import binascii
import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from threnody import nfc

from . import catalog, stations
from .covers import CoverError, icon, is_icon
from .playlist import START, Edge, Node, Playlist
from .segue import Blending

VERSION = 1


class SavedNode(BaseModel):
    """Has either a track or a playlist."""

    id: str = Field(min_length=1, max_length=64)
    track: str = Field(default="", max_length=200)
    playlist: str = ""  # its name
    artist: str = ""
    title: str = ""
    album: str = ""


class SavedEdge(BaseModel):
    source: str
    target: str
    weight: float = 1.0


class SavedPlaylist(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=stations.MAX_NAME
        ),
    ]
    blend: Blending = Blending.NORMAL
    notes: str = Field(default="", max_length=stations.MAX_NOTES)
    nodes: list[SavedNode]
    edges: list[SavedEdge]
    icon: str = ""  # PNG in base64


class Backup(BaseModel):
    cortege: Literal["playlists"] = "playlists"  # what kind of file it is
    version: int = VERSION
    playlists: list[SavedPlaylist]  # each one after those in it


class Existing(StrEnum):
    """What to do with a playlist that is there already, but not as in the file."""

    REPLACE = "replace"
    COPY = "copy"  # the one from the file gets another name


@dataclass
class Restored:
    """What an import does, with the names of the playlists."""

    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)  # replaced
    same: list[str] = field(default_factory=list)  # nothing to do
    unknown: list[str] = field(default_factory=list)  # tracks that are in no album
    outer: list[int] = field(default_factory=list)  # ids of those not in another one


class _Undo(Exception):
    """Ends a transaction that was only for trying."""


def save(con: sqlite3.Connection, ids: Iterable[int]) -> Backup:
    """The playlists and all that are in them."""
    with catalog.transaction(con):
        found: dict[int, SavedPlaylist] = {}
        for id in ids:
            _save(con, id, found)
    return Backup(playlists=list(found.values()))


def _save(con: sqlite3.Connection, id: int, found: dict[int, SavedPlaylist]) -> None:
    if id in found:
        return
    stored = stations.playlist(con, id)
    graph = stations.from_json(stored.graph)
    for part in graph.contained():
        _save(con, part, found)
    picture = stations.icon(con, id, stored.icon) if stored.icon else None
    nodes = [graph.nodes[id] for id in graph.order if id in graph.nodes]
    rows = stations.track_rows(con, [n.track for n in nodes if n.track])
    found[id] = SavedPlaylist(
        name=stored.name,
        blend=stored.blend,
        notes=stored.notes,
        nodes=[_node(n, rows.get(n.track), found) for n in nodes],
        edges=[
            SavedEdge(source=e.source, target=e.target, weight=e.weight)
            for source in (START, *(n.id for n in nodes))
            for e in graph.after(source)
        ],
        icon=base64.b64encode(picture).decode() if picture else "",
    )


def _node(
    node: Node, row: sqlite3.Row | None, found: dict[int, SavedPlaylist]
) -> SavedNode:
    if node.playlist is not None:
        return SavedNode(id=node.id, playlist=found[node.playlist].name)
    if row is None:
        return SavedNode(id=node.id, track=node.track)
    artists = catalog.names(row["artist"]) or catalog.names(row["album_artist"])
    return SavedNode(
        id=node.id,
        track=node.track,
        artist=", ".join(artists),
        title=row["title"],
        album=row["album_title"],
    )


def to_text(backup: Backup) -> str:
    """JSON with a line for each node and each edge. Values that are not set are left out."""
    playlists = ",\n".join(_to_text(p) for p in backup.playlists)
    head = f'"cortege": "{backup.cortege}",\n  "version": {backup.version}'
    return f'{{\n  {head},\n  "playlists": [\n{playlists}\n  ]\n}}\n'


def _to_text(playlist: SavedPlaylist) -> str:
    values = playlist.model_dump(mode="json", exclude_defaults=True)
    lines = []
    for name, value in values.items():
        if isinstance(value, list):
            rows = ",\n".join(f"        {_json(v)}" for v in value)
            lines.append(f"      {_json(name)}: [\n{rows}\n      ]")
        else:
            lines.append(f"      {_json(name)}: {_json(value)}")
    return "    {\n" + ",\n".join(lines) + "\n    }"


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def restore(
    con: sqlite3.Connection, backup: Backup, existing: Existing | None
) -> Restored:
    """Store the playlists of a file, all of them or none. Without existing, only tell what
    Existing.REPLACE would do."""
    if backup.version != VERSION:
        raise stations.StationError(
            "the file is from a newer cortege, update this one before you import it"
        )
    saved = _in_order(backup.playlists)
    done = Restored(unknown=_unknown(con, backup.playlists))
    try:
        with catalog.transaction(con):
            ids: dict[str, int] = {}
            for playlist in saved:
                _restore(con, playlist, ids, existing or Existing.REPLACE, done)
            inside = {nfc(n.playlist) for p in saved for n in p.nodes if n.playlist}
            done.outer = [id for name, id in ids.items() if name not in inside]
            if existing is None:
                done.outer = []
                raise _Undo
    except _Undo:
        pass
    return done


def _in_order(playlists: Sequence[SavedPlaylist]) -> list[SavedPlaylist]:
    """Each playlist after those in it."""
    named = {nfc(p.name): p for p in playlists}
    if len(named) < len(playlists):
        raise stations.StationError("the file has two playlists with the same name")
    sorter: TopologicalSorter[str] = TopologicalSorter()
    for name, playlist in named.items():
        parts = [nfc(n.playlist) for n in playlist.nodes if n.playlist]
        if absent := next((p for p in parts if p not in named), None):
            raise stations.StationError(
                f"{absent} is a part of {name}, but it is not in the file"
            )
        sorter.add(name, *parts)
    try:
        return [named[name] for name in sorter.static_order()]
    except CycleError as e:
        raise stations.StationError(
            f"the playlists {', '.join(e.args[1])} contain each other"
        ) from e


def _unknown(con: sqlite3.Connection, playlists: Iterable[SavedPlaylist]) -> list[str]:
    nodes = [n for p in playlists for n in p.nodes if n.track]
    known = stations.track_rows(con, [n.track for n in nodes])
    return list(dict.fromkeys(_label(n) for n in nodes if n.track not in known))


def _label(node: SavedNode) -> str:
    return f"{node.artist}: {node.title} ({node.album})" if node.title else node.track


def _restore(
    con: sqlite3.Connection,
    saved: SavedPlaylist,
    ids: dict[str, int],
    existing: Existing,
    done: Restored,
) -> None:
    """Store one playlist and add its id to ids, which has those in it already."""
    name = nfc(saved.name)
    graph = Playlist(
        [
            Node(n.id, n.track, ids[nfc(n.playlist)] if n.playlist else None)
            for n in saved.nodes
        ],
        [Edge(e.source, e.target, e.weight) for e in saved.edges],
    )
    picture = _picture(saved)
    id = stations.named(con, name)
    if id is not None:
        old = stations.playlist(con, id)
        is_same = (
            _content(stations.from_json(old.graph)) == _content(graph)
            and (old.blend, old.notes) == (saved.blend, nfc(saved.notes))
            and old.icon == stations.stamp(picture)
        )
        if is_same:
            ids[name] = id
            done.same.append(name)
            return
        if existing is Existing.REPLACE:
            stations.change_playlist(con, id, name, graph, old.changed)
            done.changed.append(name)
        else:
            id = None
    if id is None:
        stored = stations.free_name(con, name)
        id = stations.save_playlist(con, stored, graph)
        done.new.append(stored)
    ids[name] = id
    stations.set_blend(con, id, saved.blend)
    stations.set_icon(con, id, picture)
    stations.set_notes(con, id, saved.notes, stations.playlist(con, id).notes)


def _content(graph: Playlist) -> tuple[object, ...]:
    """What makes two graphs the same, whatever the order in which they were stored."""
    return graph.nodes, {id: graph.after(id) for id in (START, *graph.nodes)}


def _picture(saved: SavedPlaylist) -> bytes | None:
    if not saved.icon:
        return None
    try:
        data = base64.b64decode(saved.icon, validate=True)
        return data if is_icon(data) else icon(data)
    except (binascii.Error, CoverError) as e:
        raise stations.StationError(
            f"the picture of {saved.name} in the file is damaged"
        ) from e
