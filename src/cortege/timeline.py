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
from dataclasses import dataclass

from . import catalog
from .playlist import Nested, Step
from .stations import Channel, load_nested, split, track_rows

log = logging.getLogger(__name__)

AHEAD = 300.0  # seconds that are planned at least
LEAD = 30.0  # a new timeline begins this long ago, so streams have sound in reserve
KEPT = 20  # past plays in memory
NEAR = 10.0  # plays starting this soon are not replaced, a stream may have them already
EXACT = 0.5  # a smaller difference in length comes from seeking in a lossy file
UNKNOWN_GAIN = -6.0  # dB, for files without ReplayGain; about the usual value


@dataclass(eq=False)
class Play:
    node: str  # as in playlist.Step
    track: str
    label: str  # for players that show one line of text
    duration: float  # seconds, as the catalog has it until the end was reached
    gain: float  # dB
    start: float = 0.0  # Unix time
    measured: bool = False
    failed: bool = False
    row: int | None = None  # in the table play, once it has begun
    stored: bool = True  # whether the row is up to date

    @property
    def end(self) -> float:
        return self.start + self.duration


class Timeline:
    """The plays of one channel. All methods can be called from any thread."""

    def __init__(self, channel: Channel, rng: random.Random | None = None) -> None:
        self.channel = channel
        self._rng = rng or random.Random()
        self._lock = threading.RLock()
        self._plays: list[Play] = []
        self._playlist: Nested | None = None
        self._tracks: dict[str, sqlite3.Row] = {}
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
            self._plays = [stored_play(con, row) for row in reversed(last)]
            row = con.execute(
                "SELECT ahead FROM channel WHERE id = ?", [self.channel.id]
            ).fetchone()
            self._ahead = row["ahead"] if row else None
            if self._plays and self._ahead:
                nodes: list[str] = json.loads(self._ahead)
                assert self._playlist is not None
                steps = [s for n in nodes if (s := self._playlist.step(n))]
                self._append(steps, self._plays[-1].end)
            self.fill(now)

    def _read_playlist(self, con: sqlite3.Connection) -> None:
        self._playlist = load_nested(con, self.channel.playlist)
        self.refresh(con)

    def refresh(self, con: sqlite3.Connection) -> None:
        """Take over what the catalog says about the tracks now."""
        with self._lock:
            if self._playlist:
                self._tracks = track_rows(con, self._playlist.tracks())

    def replace(self, con: sqlite3.Connection, channel: Channel, now: float) -> None:
        """Go on with a changed or another playlist after the current track."""
        with self._lock:
            same = channel.playlist == self.channel.playlist
            self.channel = channel
            self._read_playlist(con)
            assert self._playlist is not None
            self._plays = [p for p in self._plays if p.start <= now + NEAR]
            if self._plays:
                last = self._plays[-1]
                steps = self._playlist.walk_after(last.node, self._rng) if same else None
                if steps:
                    self._append(steps, last.end)
            self.fill(now)

    def fill(self, now: float) -> None:
        """Plan ahead. If the channel has no playable track, there are no plays."""
        with self._lock:
            if self._playlist is None:
                return
            if not self._plays or self._plays[-1].end < now - LEAD:
                end = now - LEAD
            else:
                end = self._plays[-1].end
            while end < now + AHEAD:
                then = self._append(self._playlist.walk(self._rng), end)
                if then - end < 1:
                    break
                end = then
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

    def _append(self, steps: list[Step], start: float) -> float:
        """Add plays for the tracks that can be played; return when the last one ends."""
        tracks = [(s.node, s.track) for s in steps if playable(self._tracks.get(s.track))]
        before = split(self._plays[-1].track)[0] if self._plays else None
        for i, (id, track) in enumerate(tracks):
            row = self._tracks[track]
            after = split(tracks[i + 1][1])[0] if i + 1 < len(tracks) else None
            whole = row["album"] in (before, after)
            before = row["album"]
            play = Play(id, track, label(row), row["duration"], gain(row, whole), start)
            self._plays.append(play)
            start = play.end
        return start

    def at(self, moment: float) -> Play | None:
        """The play at a moment, or the first one after it."""
        with self._lock:
            return next((p for p in self._plays if p.end > moment), None)

    def after(self, play: Play, now: float) -> Play | None:
        with self._lock:
            self.fill(now)
            if play in self._plays:
                i = self._plays.index(play) + 1
                return self._plays[i] if i < len(self._plays) else None
            return self.at(play.end)

    def finished(self, play: Play, duration: float, *, failed: bool = False) -> None:
        """Correct the length of a play, and with it the start of all later ones."""
        with self._lock:
            difference = duration - play.duration
            if not failed and play.measured and abs(difference) < EXACT:
                return
            play.duration = duration
            play.measured = True
            play.failed = failed
            play.stored = False
            if play in self._plays:
                for later in self._plays[self._plays.index(play) + 1 :]:
                    later.start += difference
                    later.stored = False

    def around(self, now: float, before: int, after: int) -> list[Play]:
        """The current play with some before and after it."""
        with self._lock:
            i = next((i for i, p in enumerate(self._plays) if p.end > now), None)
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
                "INSERT INTO play (channel, node, album, track, start, duration, gain, "
                "failed) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    self.channel.id,
                    play.node,
                    *split(play.track),
                    play.start,
                    play.duration,
                    play.gain,
                    play.failed,
                ],
            )
            play.row = cursor.lastrowid
        elif not play.stored:
            con.execute(
                "UPDATE play SET start = ?, duration = ?, failed = ? WHERE id = ?",
                [play.start, play.duration, play.failed, play.row],
            )
        play.stored = True


def stored_play(con: sqlite3.Connection, row: sqlite3.Row) -> Play:
    track = f"{row['album']}/{row['track']}"
    found = track_rows(con, [track]).get(track)
    return Play(
        row["node"],
        track,
        label(found) if found else "",
        row["duration"],
        row["gain"],
        row["start"],
        failed=bool(row["failed"]),
        row=row["id"],
    )


def playable(row: sqlite3.Row | None) -> bool:
    return bool(row and row["duration"] and not row["missing"] and not row["gone"])


def label(row: sqlite3.Row) -> str:
    artist = catalog.names(row["artist"]) or catalog.names(row["album_artist"])
    return f"{', '.join(artist)} - {row['title']}"


def gain(row: sqlite3.Row, whole: bool) -> float:
    """The change in dB. Next to a track of the same album (whole) the gain of the album
    is used, or the volume would jump where one runs into the other."""
    kind = "album" if whole and row["album_gain"] is not None else "track"
    value = row[f"{kind}_gain"]
    if value is None:
        return UNKNOWN_GAIN
    peak = row[f"{kind}_peak"]
    return min(value, -20 * math.log10(peak)) if peak else value
