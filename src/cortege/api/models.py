"""The bodies of the requests and answers about the library, channels and playlists. They are
in one module because they have parts in common."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from .. import stations
from ..meter import MeterState
from ..scanner import ScanState
from ..segue import Blending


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
    # Why cortege cannot write album.toml files into the library, None if it can.
    read_only: str | None
    measuring: MeterState  # of the loudness of the tracks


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


class Silence(BaseModel):
    start: float  # seconds from the beginning
    length: float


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
    silence: Silence | None  # as in FoundTrack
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
    silence: Silence | None  # the longest between two sounds, if it was measured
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


# A limit in EdgeItem would also apply to what is read, and playlists that were stored before
# there was one may have larger weights.
class NewEdge(EdgeItem):
    weight: float = Field(1.0, gt=0, le=1)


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
    notes: str  # what it is for, what belongs in it and what does not


class PlaylistDetail(BaseModel):
    id: int
    name: str
    changed: str  # names this version when it is saved again
    icon: str | None  # like the covers as in PlaylistItem
    covers: list[str]
    blend: Blending  # how early the next track begins
    notes: str  # as in PlaylistItem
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
    edges: list[NewEdge]


class Switch(BaseModel):
    on: bool


class BlendChoice(BaseModel):
    blend: Blending


class ImportResult(BaseModel):
    """The names of the playlists."""

    new: list[str]
    changed: list[str]  # those that are replaced
    same: list[str]  # there already as in the file
    unknown: list[str]  # tracks that are no longer in the library
    outer: list[int]  # ids of those that are in no other one of the file, once stored


class ChangedNotes(BaseModel):
    notes: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=stations.MAX_NOTES)
    ]
    before: str  # the notes these were made from, exactly as they were read
