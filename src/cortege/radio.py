"""All channels: keeps their timelines going and starts their streams."""

import contextlib
import logging
import shutil
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from . import catalog, clips
from .describe import nfc
from .playlist import PlaylistError
from .sender import Hls, Mp3, Source
from .stations import Channel, StationError, channels, split
from .timeline import Play, Timeline
from .worker import Worker

log = logging.getLogger(__name__)

TICK = 5.0  # seconds
# A player reports every 15 seconds, but a browser may slow down a page in the
# background to one report a minute.
LISTENER_GONE = 90.0
LEFT = 1000  # so many of those who have left are remembered


class Station:
    """A channel on air."""

    def __init__(self, timeline: Timeline, source: Source, folder: Path) -> None:
        self.timeline = timeline
        self.hls = Hls(source, folder)
        self.mp3 = Mp3(source)
        self.counted = 0  # listeners as stored last
        self._seen: dict[str, float] = {}
        self._left: dict[str, None] = {}  # the latest last

    @property
    def channel(self) -> Channel:
        return self.timeline.channel

    def seen(self, listener: str) -> None:
        """A player says that somebody listens. Requests for segments do not count as
        listeners, because a proxy may answer them."""
        self._seen[listener] = time.time()

    def left(self, listener: str) -> None:
        self._seen.pop(listener, None)
        self._left[listener] = None
        for oldest in list(self._left)[:-LEFT]:
            self._left.pop(oldest, None)

    def has_left(self, listener: str) -> bool:
        return listener in self._left

    def listeners(self) -> int:
        limit = time.time() - LISTENER_GONE
        self._seen = {k: v for k, v in list(self._seen.items()) if v > limit}
        return len(self._seen) + len(self.mp3.listeners)

    def stop(self) -> None:
        self.hls.stop()
        self.mp3.stop()


class Radio:
    def __init__(
        self, database: Path, library: Path, missing: Callable[[], object]
    ) -> None:
        self.database = database
        self.library = library.resolve()
        self.clips = database.parent / clips.FOLDER
        self.stations: dict[str, Station] = {}
        self._missing = missing
        self._folder = Path()
        self._asked = 0  # calls of update_now()
        self._done = 0  # those answered
        self._changed = threading.Condition()
        self._worker = Worker("radio", self._run)

    def start(self) -> None:
        self._folder = Path(tempfile.mkdtemp(prefix="cortege-"))
        clips.remove_old(self.clips)
        with contextlib.closing(catalog.connect(self.database)) as con:
            # No player has reported yet.
            now = time.time()
            for channel in channels(con):
                con.execute(
                    "INSERT OR REPLACE INTO audience VALUES (?, ?, 0)", [channel.id, now]
                )
            self.tick(con)
        self._worker.start()

    def stop(self) -> None:
        self._worker.end()
        with self._changed:
            self._changed.notify_all()
        self._worker.stop()
        for station in self.stations.values():
            station.stop()
        shutil.rmtree(self._folder, ignore_errors=True)

    def _run(self) -> None:
        with contextlib.closing(catalog.connect(self.database)) as con:
            while True:
                with self._changed:
                    self._changed.wait_for(
                        lambda: self._worker.stopping or self._asked > self._done, TICK
                    )
                    if self._worker.stopping:
                        break
                    asked = self._asked
                try:
                    self.tick(con)
                except sqlite3.Error as e:
                    log.error("radio: %s", e)
                finally:
                    with self._changed:
                        self._done = asked
                        self._changed.notify_all()
            for station in self.stations.values():
                with contextlib.suppress(sqlite3.Error):
                    station.timeline.store(con, time.time())

    def update_now(self) -> None:
        """Take over a change in the database and return when that is done."""
        with self._changed:
            self._asked += 1
            asked = self._asked
            self._changed.notify_all()
            self._changed.wait_for(lambda: self._done >= asked, TICK)

    def tick(self, con: sqlite3.Connection) -> None:
        """Take over changed channels and playlists, and store what was played."""
        wanted = {c.id: c for c in channels(con)}
        for id in self.stations.keys() - wanted.keys():
            self._remove(con, id)
        for channel in wanted.values():
            with self._apart(channel.id):
                self._update(con, channel)
        # Requests go through this dictionary in other threads, so it is replaced.
        order = [id for id in wanted if id in self.stations]
        self.stations = {id: self.stations[id] for id in order}
        for station in self.stations.values():
            with self._apart(station.channel.id):
                now = time.time()
                station.timeline.fill(now)
                station.timeline.store(con, now)
                self._count(con, station, now)

    @contextlib.contextmanager
    def _apart(self, channel: str) -> Iterator[None]:
        """Log what goes wrong with one channel, so that the others go on. An error of the
        database concerns all of them."""
        try:
            yield
        except sqlite3.Error:
            raise
        except (PlaylistError, StationError) as e:
            log.error("channel %s: the playlist cannot be used: %s", channel, e)
        except Exception as e:  # whatever it is, the other channels have to go on
            self._worker.report(f"channel {channel}", e)

    def _update(self, con: sqlite3.Connection, channel: Channel) -> None:
        now = time.time()
        station = self.stations.get(channel.id)
        if station is None:
            timeline = Timeline(channel)
            timeline.load(con, now)
            source = Source(timeline, self.locate, self._missing_file)
            station = Station(timeline, source, self._folder / channel.id)
            self.stations = {**self.stations, channel.id: station}
        elif (channel.playlist, channel.changed) != (
            station.channel.playlist,
            station.channel.changed,
        ):
            station.timeline.replace(con, channel, now)
        else:
            station.timeline.update(channel, now)

    def _remove(self, con: sqlite3.Connection, id: str) -> None:
        station = self.stations[id]
        self.stations = {k: v for k, v in self.stations.items() if k != id}
        station.stop()
        if station.counted:
            con.execute("INSERT INTO audience VALUES (?, ?, 0)", [id, time.time()])

    def _count(self, con: sqlite3.Connection, station: Station, now: float) -> None:
        if (listeners := station.listeners()) != station.counted:
            con.execute(
                "INSERT OR REPLACE INTO audience VALUES (?, ?, ?)",
                [station.channel.id, now, listeners],
            )
            station.counted = listeners

    def refresh(self) -> None:
        """Take over the catalog after a scan."""
        with contextlib.closing(catalog.connect(self.database)) as con:
            for station in self.stations.values():
                station.timeline.refresh(con, time.time())

    def _missing_file(self) -> None:
        self._missing()

    def locate(self, play: Play) -> Path | None:
        """The file as the catalog knows it now, or None if it is not there."""
        if clips.is_clip(play.track):
            path = clips.path_of(self.clips, play.track)
            return path if path.is_file() else None
        with contextlib.closing(catalog.connect(self.database)) as con:
            return find_file(con, self.library, *split(play.track))


def find_file(
    con: sqlite3.Connection, library: Path, album: str, track: str
) -> Path | None:
    row = con.execute(
        "SELECT a.folder, t.file FROM track t JOIN album a ON a.id = t.album "
        "WHERE t.album = ? AND t.id = ?",
        [album, track],
    ).fetchone()
    if row is None:
        return None
    path = library / row["folder"] / row["file"]
    if not path.is_file():
        # album.toml and the disk may use different Unicode forms.
        with contextlib.suppress(OSError):
            same = (p for p in path.parent.iterdir() if nfc(p.name) == nfc(path.name))
            path = next(same, path)
    # The name comes from album.toml and must not lead out of the library.
    if path.is_file() and path.resolve().is_relative_to(library.resolve()):
        return path
    return None
