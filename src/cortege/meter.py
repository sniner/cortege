"""Measuring the tracks of the library in the background.

It takes hours for a large library, once. A measurement belongs to the stamp that the scan
gave to the file, so it is no longer valid when the file is replaced.
"""

import contextlib
import logging
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path

from pydantic import BaseModel

from . import catalog
from .levels import VERSION, Levels, NotMeasured, Silence, measure, pack
from .radio import find_file

log = logging.getLogger(__name__)

BATCH = 50  # tracks that are looked up at a time

# What is on air comes first, then what is in a playlist.
WANTED = """
WITH RECURSIVE
heard (playlist) AS (
    SELECT playlist FROM channel WHERE on_air
    UNION SELECT part.contains FROM part JOIN heard ON part.playlist = heard.playlist
),
used (track, rank) AS (
    SELECT node.value ->> 'track', max(1 + (p.id IN (SELECT playlist FROM heard)))
    FROM playlist p, json_each(p.graph, '$.nodes') node GROUP BY 1
)
SELECT t.album, t.id, t.stamp FROM track t
JOIN album a ON a.id = t.album
LEFT JOIN level l ON l.album = t.album AND l.track = t.id
LEFT JOIN used ON used.track = t.album || '/' || t.id
WHERE NOT a.gone AND NOT t.missing AND t.stamp IS NOT NULL
AND (l.stamp IS NOT t.stamp OR l.version IS NOT ?)
ORDER BY coalesce(used.rank, 0) DESC, a.artist_sort, a.year, t.album, t.position
"""
COUNTS = """
SELECT count(*) AS total, count(l.track) AS done FROM track t
JOIN album a ON a.id = t.album
LEFT JOIN level l ON l.album = t.album AND l.track = t.id AND l.stamp = t.stamp
AND l.version = ?
WHERE NOT a.gone AND NOT t.missing AND t.stamp IS NOT NULL
"""


class MeterState(BaseModel):
    running: bool = False
    done: int = 0
    total: int = 0
    failed: int = 0  # files that could not be measured since the service was started


class Meter:
    """Measures what is not measured yet, in a thread of its own."""

    def __init__(
        self,
        database: Path,
        library: Path,
        jobs: int,
        measure: Callable[[Path], Levels] = measure,
    ) -> None:
        self.database = database
        self.library = library
        self.jobs = jobs
        self.state = MeterState()
        self._measure = measure
        # Tried without success: by album and track, with the stamp of the file.
        self._failed: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()
        self._again = False
        self._stop = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Measure what is missing. While that goes on, look again at the end of it."""
        with self._lock:
            self._again = True
            if self._thread is None and not self._stop:
                self._thread = threading.Thread(
                    target=self._run, name="meter", daemon=True
                )
                self._thread.start()

    def stop(self) -> None:
        """Return when the files that are being read are done."""
        with self._lock:
            self._stop = True
            thread = self._thread
        if thread:
            thread.join(timeout=5)

    def _run(self) -> None:
        while True:
            with self._lock:
                if self._stop or not self._again:
                    self._thread = None
                    return
                self._again = False
            try:
                self._work()
            except sqlite3.Error as e:
                log.error("measuring stopped: %s", e)
            finally:
                self.state = self.state.model_copy(update={"running": False})

    def _work(self) -> None:
        with (
            contextlib.closing(catalog.connect(self.database)) as con,
            ThreadPoolExecutor(self.jobs, thread_name_prefix="meter") as pool,
        ):
            while rows := self._wanted(con):
                self._count(con, running=True)
                paths = [
                    find_file(con, self.library, row["album"], row["id"]) for row in rows
                ]
                for row, levels in zip(rows, pool.map(self._try, paths), strict=True):
                    if self._stop:
                        return
                    if levels:
                        store(con, row, levels)
                        self.state.done += 1
                    else:
                        self._failed[row["album"], row["id"]] = row["stamp"]
                        self.state.failed = len(self._failed)
            self._count(con, running=False)

    def _wanted(self, con: sqlite3.Connection) -> list[sqlite3.Row]:
        rows = con.execute(WANTED, [VERSION])
        return list(islice((r for r in rows if not self._has_failed(r)), BATCH))

    def _has_failed(self, row: sqlite3.Row) -> bool:
        return self._failed.get((row["album"], row["id"])) == row["stamp"]

    def _try(self, path: Path | None) -> Levels | None:
        # The next scan reports a file that is not there.
        if path is None or self._stop:
            return None
        try:
            return self._measure(path)
        except NotMeasured as e:
            log.warning("%s cannot be measured: %s", path, e)
            return None

    def _count(self, con: sqlite3.Connection, *, running: bool) -> None:
        total, done = con.execute(COUNTS, [VERSION]).fetchone()
        self.state = MeterState(
            running=running, done=done, total=total, failed=len(self._failed)
        )


def store(con: sqlite3.Connection, track: sqlite3.Row, levels: Levels) -> None:
    silence = levels.silence or Silence(0.0, 0.0)
    con.execute(
        "INSERT OR REPLACE INTO level VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            *(track["album"], track["id"], track["stamp"], VERSION),
            *(levels.duration, levels.loudness, levels.first, levels.last),
            *(pack(levels.head), pack(levels.tail)),
            *(silence.start, silence.length),
        ],
    )
