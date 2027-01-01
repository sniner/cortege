"""What a channel plays, and when.

A channel goes on whether anybody listens or not. So the plays are computed ahead with
the lengths from the catalog, and a stream can be started at any point of them.
"""

import json
import logging
import math
import random
import sqlite3
import threading
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import groupby, pairwise

from . import catalog, clips
from .clips import Clip, is_clip
from .levels import stored
from .playlist import Nested, Step
from .segue import Blending, Joint, Piece, choose
from .stations import Channel, load_nested, split, track_rows

log = logging.getLogger(__name__)

AHEAD = 300.0  # seconds that are planned at least
LEAD = 30.0  # a new timeline begins this long ago, so streams have sound in reserve
KEPT = 20  # past plays in memory
NEAR = 10.0  # plays starting this soon are not replaced, a stream may have them already
ROUNDED = 0.001  # seconds
EXACT = 0.5  # a smaller difference in length comes from seeking in a lossy file
UNKNOWN_GAIN = -6.0  # dB, for files without ReplayGain; about the usual value


@dataclass(eq=False)
class Play:
    node: str  # as in playlist.Step; the same as track for a clip
    track: str
    label: str  # for players that show one line of text
    piece: Piece
    gain: float  # dB
    start: float = 0.0  # Unix time
    duration: float = 0.0  # seconds that are played, set by Plays
    skip: float = 0.0  # seconds of the file that are left out at its beginning
    read: float = -math.inf  # Unix time; until then a stream may have it already
    measured: bool = False
    failed: bool = False
    row: int | None = None  # in the table play, once it has begun
    stored: bool = True  # whether the row is up to date

    @property
    def end(self) -> float:
        return self.start + self.duration

    @property
    def cut(self) -> bool:
        """Whether it ends before its file does."""
        return self.skip + self.duration < self.piece.length - ROUNDED

    def set(self, start: float, begin: float, end: float) -> None:
        """begin and end are seconds from the beginning of the file."""
        if (start, begin, end - begin) != (self.start, self.skip, self.duration):
            self.start = start
            self.skip = begin
            self.duration = end - begin
            self.stored = False

    def as_played(self, duration: float) -> Piece:
        """The piece if the file ends after this duration, whatever was measured."""
        return replace(self.piece, length=self.skip + duration, levels=None)


class Plays:
    """Tracks one after the other. All methods can be called from any thread."""

    def __init__(self, name: str, blending: Blending = Blending.NORMAL) -> None:
        self.name = name
        self._blending = blending
        self._lock = threading.RLock()
        self._plays: list[Play] = []
        self._tracks: dict[str, sqlite3.Row] = {}

    @classmethod
    def of(
        cls,
        con: sqlite3.Connection,
        name: str,
        tracks: Sequence[str],
        blending: Blending,
    ) -> "Plays":
        """Those of the tracks that can be played, from the moment 0 on."""
        plays = cls(name, blending)
        plays._tracks = track_rows(con, tracks)
        plays._append([Step(track, track) for track in tracks])
        return plays

    def all(self) -> list[Play]:
        with self._lock:
            return list(self._plays)

    def _append(self, steps: list[Step], start: float | None = None) -> None:
        """Add plays for the tracks that can be played, as _add() does."""
        steps = [s for s in steps if playable(self._tracks.get(s.track))]
        before = [p.track for p in self._plays[-1:]]
        whole = beside_their_album([*before, *(s.track for s in steps)])[len(before) :]
        plays = []
        for step, album in zip(steps, whole, strict=True):
            row = self._tracks[step.track]
            plays.append(
                Play(step.node, step.track, label(row), piece(row), gain(row, album))
            )
        self._add(plays, start)

    def _add(self, plays: list[Play], start: float | None = None) -> None:
        """Put plays at the end. With start, the first one begins then and has nothing to
        do with those before it."""
        if not plays:
            return
        first = len(self._plays)
        self._plays += plays
        if start is not None or not first:
            plays[0].set(start or 0.0, 0.0, plays[0].piece.length)
            first += 1
        self._connect(first)

    def _connect(self, first: int) -> None:
        """Join each play from the number first on with the one before it. This is what
        gives a play its start and its length, so it has to follow every change."""
        for one, two in pairwise(self._plays[max(first - 1, 0) :]):
            segue = choose(one.piece, two.piece, self._blending)
            joint = segue.join(one.piece, two.piece)
            if one.start + joint.end - one.skip < one.read:
                joint = Joint(one.skip + one.duration, joint.begin)
            one.set(one.start, one.skip, joint.end)
            overlap = min(joint.overlap, max(one.end - one.read, 0.0))
            two.set(one.end - overlap, joint.begin, two.piece.length)

    def at(self, moment: float) -> Play | None:
        """The play at a moment, or the first one after it. While one goes over into the
        next, that is the next."""
        with self._lock:
            i = self._index(moment)
            return None if i is None else self._plays[i]

    def _index(self, moment: float) -> int | None:
        found = None
        for i, play in enumerate(self._plays):
            if play.end > moment and (found is None or play.start <= moment):
                found = i
        return found

    def sounding(self, moment: float) -> list[Play]:
        """All plays that are heard at a moment."""
        with self._lock:
            return [p for p in self._plays if p.start <= moment < p.end]

    def after(self, play: Play, now: float) -> Play | None:
        with self._lock:
            if play in self._plays:
                i = self._plays.index(play) + 1
                return self._plays[i] if i < len(self._plays) else None
            return self.at(play.end)

    def _next(self, play: Play) -> Play | None:
        """The next one, if both are among the plays that are kept."""
        i = self._plays.index(play) + 1 if play in self._plays else len(self._plays)
        return self._plays[i] if i < len(self._plays) else None

    def finished(self, play: Play, duration: float, *, failed: bool = False) -> None:
        """Correct the length of a play, and with it the start of all later ones. One that
        has failed is silent, at least until those before it have ended: what follows may
        be an announcement."""
        with self._lock:
            exact = EXACT if play.measured else ROUNDED
            play.measured = True
            if not failed and abs(duration - play.duration) < exact:
                return
            following = self._next(play)
            if failed and play in self._plays[1:]:
                before = self._plays[self._plays.index(play) - 1]
                duration = max(duration, before.end - play.start)
            # When the next one is heard already, it cannot begin at another time.
            begun = following and following.start < min(play.end, play.start + duration)
            play.piece = play.as_played(duration)
            play.failed = failed
            play.set(play.start, play.skip, play.skip + duration)
            play.stored = False
            if following and not begun:
                self._connect(self._plays.index(following))


class Timeline(Plays):
    """The plays of one channel, planned ahead."""

    def __init__(self, channel: Channel, rng: random.Random | None = None) -> None:
        super().__init__(channel.id, channel.blend)
        self.channel = channel
        self._rng = rng or random.Random()
        self._playlist: Nested | None = None
        self._ahead: str | None = None  # as stored in the database

    def load(self, con: sqlite3.Connection, now: float) -> None:
        """Go on where the channel was when the service was stopped."""
        with self._lock:
            self._read_playlist(con)
            last = con.execute(
                "SELECT * FROM play WHERE channel = ? ORDER BY start DESC, id DESC "
                "LIMIT ?",
                [self.channel.id, KEPT],
            ).fetchall()
            self._plays = [stored_play(con, row, now) for row in reversed(last)]
            row = con.execute(
                "SELECT ahead FROM channel WHERE id = ?", [self.channel.id]
            ).fetchone()
            self._ahead = row["ahead"] if row else None
            if self._plays and self._ahead:
                self._plan(con, json.loads(self._ahead))
            self.fill(now)

    def _plan(self, con: sqlite3.Connection, nodes: list[str]) -> None:
        """Add the plays that were to come when the service was stopped."""
        assert self._playlist is not None
        for once, group in groupby(nodes, is_clip):
            if once:
                found = [clip for n in group if (clip := clips.find(con, n))]
                self._add([clip_play(clip) for clip in found])
            else:
                self._append([s for n in group if (s := self._playlist.step(n))])

    def _read_playlist(self, con: sqlite3.Connection) -> None:
        self._playlist = load_nested(con, self.channel.playlist)
        self._tracks = track_rows(con, self._playlist.tracks())

    def tracks(self) -> list[sqlite3.Row]:
        """The tracks of the playlist, from the first to the last, as track_rows() has
        them."""
        with self._lock:
            refs = self._playlist.tracks() if self._playlist else []
            return [self._tracks[ref] for ref in refs if ref in self._tracks]

    def refresh(self, con: sqlite3.Connection, now: float) -> None:
        """Take over what the catalog says about the tracks now. A round of a long
        playlist takes days, so this also applies to the plays that are planned."""
        with self._lock:
            if self._playlist is None:
                return
            self._tracks = track_rows(con, self._playlist.tracks())
            begun = self._begun(now)
            # A clip between two tracks does not change how loud they are.
            before = [p for p in self._plays[:begun] if not is_clip(p.track)][-1:]
            planned = [p for p in self._plays[begun:] if not is_clip(p.track)]
            whole = beside_their_album([p.track for p in before + planned])
            for play, album in zip(planned, whole[len(before) :], strict=True):
                row = self._tracks.get(play.track)
                if row and playable(row):
                    play.label = label(row)
                    play.piece = piece(row)
                    play.gain = gain(row, album)
            self._connect(begun)

    def replace(self, con: sqlite3.Connection, channel: Channel, now: float) -> None:
        """Go on with a changed or another playlist after the current track."""
        with self._lock:
            same = channel.playlist == self.channel.playlist
            self.channel = channel
            self._blending = channel.blend
            self._read_playlist(con)
            assert self._playlist is not None
            begun = self._begun(now)
            waiting = [p for p in self._plays[begun:] if is_clip(p.track)]
            del self._plays[begun:]
            if self._plays:
                self._add(waiting)
                last = next(
                    (p for p in reversed(self._plays) if not is_clip(p.track)), None
                )
                steps = (
                    self._playlist.walk_after(last.node, self._rng)
                    if same and last
                    else None
                )
                if steps:
                    self._append(steps)
            self.fill(now)

    def update(self, channel: Channel, now: float) -> None:
        """Take over a change that leaves the tracks to come as they are."""
        with self._lock:
            self.channel = channel
            if channel.blend is not self._blending:
                self._blending = channel.blend
                self._connect(self._begun(now))

    def _begun(self, now: float) -> int:
        """The number of plays that can no longer be changed. The last of them can still
        get another end, but not one that is too near."""
        begun = sum(p.start <= now + NEAR for p in self._plays)
        if begun:
            self._plays[begun - 1].read = now + NEAR
        return begun

    def insert(self, clip: Clip, now: float) -> Play | None:
        """Play a clip after the current track and the clips that wait already. Return
        None if the channel plays nothing."""
        with self._lock:
            self.fill(now)
            if not (i := self._begun(now)):
                return None
            while i < len(self._plays) and is_clip(self._plays[i].track):
                i += 1
            play = clip_play(clip)
            self._plays.insert(i, play)
            self._connect(i)
            return play

    def withdraw(self, track: str, now: float) -> bool:
        """Take a clip out again. Return False if it has begun or is about to."""
        with self._lock:
            for i in range(self._begun(now), len(self._plays)):
                if self._plays[i].track == track:
                    del self._plays[i]
                    self._connect(i)
                    return True
            return False

    def fill(self, now: float) -> None:
        """Plan ahead. If the channel has no playable track, there are no plays."""
        with self._lock:
            if self._playlist is None:
                return
            end = self._plays[-1].end if self._plays else -math.inf
            start = now - LEAD if end < now - LEAD else None
            end = start or end
            while end < now + AHEAD:
                self._append(self._playlist.walk(self._rng), start)
                if not self._plays or self._plays[-1].end - end < 1:
                    break
                start, end = None, self._plays[-1].end
            past = sum(p.end < now - LEAD for p in self._plays)
            # Plays that are not in the database yet have to stay.
            drop = 0
            while (
                drop < past - KEPT and self._plays[drop].stored and self._plays[drop].row
            ):
                drop += 1
            del self._plays[:drop]

    def places(self, play: Play) -> list[tuple[int, str]]:
        """The playlists a play comes from, as Nested.places() returns them."""
        with self._lock:
            return self._playlist.places(play.node) if self._playlist else []

    def after(self, play: Play, now: float) -> Play | None:
        with self._lock:
            self.fill(now)
            return super().after(play, now)

    def around(self, now: float, before: int, after: int) -> list[Play]:
        """The current play with some before and after it."""
        with self._lock:
            i = self._index(now)
            if i is None:
                return self._plays[-before:] if before else []
            return self._plays[max(0, i - before) : i + after + 1]

    def store(self, con: sqlite3.Connection, now: float) -> None:
        """Write the plays that have begun, and the nodes of those to come."""
        with self._lock:
            if self._to_come(now) == self._ahead and all(
                p.row and p.stored for p in self._plays if p.start <= now
            ):
                return
        # The database may be busy with a scan. The streams must not have to wait for
        # that, so the lock is taken second.
        with catalog.transaction(con), self._lock:
            for play in self._plays:
                if play.start <= now:
                    self._store(con, play)
            self._ahead = self._to_come(now)
            con.execute(
                "UPDATE channel SET ahead = ? WHERE id = ?",
                [self._ahead, self.channel.id],
            )

    def _to_come(self, now: float) -> str:
        return json.dumps([p.node for p in self._plays if p.start > now])

    def _store(self, con: sqlite3.Connection, play: Play) -> None:
        if play.row is None:
            cursor = con.execute(
                "INSERT INTO play (channel, node, album, track, start, duration, skip, "
                "gain, failed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    self.channel.id,
                    play.node,
                    *split(play.track),
                    play.start,
                    play.duration,
                    play.skip,
                    play.gain,
                    play.failed,
                ],
            )
            play.row = cursor.lastrowid
        elif not play.stored:
            con.execute(
                "UPDATE play SET start = ?, duration = ?, skip = ?, failed = ? WHERE id = ?",
                [play.start, play.duration, play.skip, play.failed, play.row],
            )
        play.stored = True


def clip_play(clip: Clip) -> Play:
    return Play(clip.track, clip.track, clip.name, Piece(clip.duration), clip.gain)


def stored_play(con: sqlite3.Connection, row: sqlite3.Row, now: float) -> Play:
    track = f"{row['album']}/{row['track']}"
    if is_clip(track):
        clip = clips.find(con, track)
        name = clip.name if clip else ""
        whole = Piece(clip.duration) if clip else None
    else:
        found = track_rows(con, [track]).get(track)
        name = label(found) if found else ""
        whole = piece(found) if found and playable(found) else None
    play = Play(
        row["node"],
        track,
        name,
        whole or Piece(row["skip"] + row["duration"]),
        row["gain"],
        row["start"],
        row["duration"],
        row["skip"],
        failed=bool(row["failed"]),
        row=row["id"],
    )
    if play.failed or play.end < now or play.piece.levels is None:
        # It is over, or its length may have been corrected already.
        play.piece = play.as_played(play.duration)
    return play


def playable(row: sqlite3.Row | None) -> bool:
    return bool(row and row["duration"] and not row["missing"] and not row["gone"])


def piece(row: sqlite3.Row) -> Piece:
    levels = stored(row)
    length = levels.duration if levels else row["duration"]
    return Piece(length, row["album"], row["position"], levels)


def label(row: sqlite3.Row) -> str:
    artist = catalog.names(row["artist"]) or catalog.names(row["album_artist"])
    return f"{', '.join(artist)} - {row['title']}"


def beside_their_album(tracks: Sequence[str]) -> list[bool]:
    """Whether each of the tracks has one of the same album right before or after it."""
    albums = [None, *(split(track)[0] for track in tracks), None]
    return [
        albums[i] in (albums[i - 1], albums[i + 1]) for i in range(1, len(albums) - 1)
    ]


def gain(row: sqlite3.Row, whole: bool) -> float:
    """The change in dB. Next to a track of the same album (whole) the gain of the album
    is used, or the volume would jump where one runs into the other."""
    kind = "album" if whole and row["album_gain"] is not None else "track"
    value = row[f"{kind}_gain"]
    if value is None:
        return UNKNOWN_GAIN
    peak = row[f"{kind}_peak"]
    return min(value, -20 * math.log10(peak)) if peak else value
