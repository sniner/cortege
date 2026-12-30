"""Measuring the tracks of the library in the background.

It takes hours for a large library, once. A measurement belongs to the stamp that the scan
gave to the file, so it is no longer valid when the file is replaced.
"""

import contextlib
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path

from pydantic import BaseModel

from . import catalog
from .levels import VERSION, Levels, NotMeasured, measure, store
from .radio import find_file

log = logging.getLogger(__name__)

BATCH = 50  # tracks that are looked up at a time
TELL_EVERY = 60.0  # seconds
RETRY = 300.0  # seconds until the next try after an interruption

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
        measure: Callable[[Path, Callable[[], bool]], Levels] = measure,
    ) -> None:
        self.database = database
        self.library = library
        self.jobs = jobs
        self.state = MeterState()
        # Called after some more tracks have been measured.
        self.measured: Callable[[], None] = lambda: None
        self._measure = measure
        # Tried without success: by album and track, with the stamp of the file.
        self._failed: dict[tuple[str, str], str] = {}
        # Tried without success for a reason that may be gone the next time.
        self._skipped: set[tuple[str, str]] = set()
        self._lock = threading.Lock()
        self._again = False
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Measure what is missing. While that goes on, look again at the end of it."""
        with self._lock:
            self._again = True
            if self._thread is None and not self._stopped.is_set():
                self._thread = threading.Thread(
                    target=self._run, name="meter", daemon=True
                )
                self._thread.start()

    def stop(self) -> None:
        """Return when the files that are being read have been given up."""
        with self._lock:
            self._stopped.set()
            thread = self._thread
        if thread:
            thread.join(timeout=5)

    def _run(self) -> None:
        try:
            while self._goes_on():
                self._skipped.clear()
                try:
                    self._work()
                except (sqlite3.Error, OSError) as e:
                    log.error("measuring is interrupted for %.0f s: %s", RETRY, e)
                    self._pause()
                    self._stopped.wait(RETRY)
                    self._again = True
                finally:
                    self._pause()
        except BaseException:
            with self._lock:
                self._thread = None
            raise

    def _goes_on(self) -> bool:
        with self._lock:
            if self._stopped.is_set() or not self._again:
                self._thread = None
                return False
            self._again = False
            return True

    def _pause(self) -> None:
        self.state = self.state.model_copy(update={"running": False})

    def _work(self) -> None:
        with (
            contextlib.closing(catalog.connect(self.database)) as con,
            ThreadPoolExecutor(self.jobs, thread_name_prefix="meter") as pool,
        ):
            told = time.monotonic()
            while rows := self._wanted(con):
                self._count(con, running=True)
                paths = [
                    find_file(con, self.library, row["album"], row["id"]) for row in rows
                ]
                for row, levels in zip(
                    rows, pool.map(self._try, rows, paths), strict=True
                ):
                    if self._stopped.is_set():
                        return
                    if levels:
                        store(con, row, levels)
                        self.state.done += 1
                    else:
                        self.state.failed = len(self._failed) + len(self._skipped)
                if self._skipped and not self._library_is_there():
                    raise FileNotFoundError(f"there is nothing in {self.library}")
                if time.monotonic() - told > TELL_EVERY:
                    self.measured()
                    told = time.monotonic()
            self._count(con, running=False)
        self.measured()

    def _library_is_there(self) -> bool:
        """The folder of a share that is not mounted is empty."""
        try:
            return any(self.library.iterdir())
        except OSError:
            return False

    def _wanted(self, con: sqlite3.Connection) -> list[sqlite3.Row]:
        rows = con.execute(WANTED, [VERSION])
        return list(islice((r for r in rows if not self._has_failed(r)), BATCH))

    def _has_failed(self, row: sqlite3.Row) -> bool:
        key = row["album"], row["id"]
        return key in self._skipped or self._failed.get(key) == row["stamp"]

    def _try(self, row: sqlite3.Row, path: Path | None) -> Levels | None:
        """The levels, or None after making a note that there are none."""
        if self._stopped.is_set():
            return None
        key = row["album"], row["id"]
        try:
            if path is None:
                raise FileNotFoundError("it is not there")
            return self._measure(path, lambda: not self._stopped.is_set())
        except NotMeasured as e:
            self._failed[key] = row["stamp"]
            log.warning("%s cannot be measured: %s", path, e)
        except OSError as e:
            if self._stopped.is_set():
                return None
            self._skipped.add(key)
            log.warning("%s is tried again later: %s", path or "/".join(key), e)
        return None

    def _count(self, con: sqlite3.Connection, *, running: bool) -> None:
        total, done = con.execute(COUNTS, [VERSION]).fetchone()
        self.state = MeterState(
            running=running,
            done=done,
            total=total,
            failed=len(self._failed) + len(self._skipped),
        )
