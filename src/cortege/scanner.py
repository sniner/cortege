"""Reading the library while the service runs: at the start, once a day and on request.
On request, the album.toml files are brought up to date first."""

import asyncio
import contextlib
import logging
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel

from . import catalog
from .albumfile import NAME
from .describe import describe, save, why_read_only
from .scan import Progress, Result, ScanRefused, scan
from .worker import Worker

log = logging.getLogger(__name__)

SHOWN_PROBLEMS = 200


class Problem(BaseModel):
    where: str
    what: str


class Updated(BaseModel):
    new: int = 0  # albums that had no album.toml
    changed: int = 0  # albums with new or renamed files


class ScanState(BaseModel):
    running: bool = False
    step: str = ""
    done: int = 0
    total: int = 0
    finished: datetime | None = None
    error: str | None = None  # why the last scan changed nothing
    # How many albums are gone, if that is why it changed nothing.
    missing: int = 0
    # What was written to the album.toml files, if that was asked for.
    updated: Updated | None = None
    problem_count: int = 0
    problems: list[Problem] = []
    undescribed: list[str] = []  # folders with music but without album.toml


class Scanner:
    """Runs one scan at a time in a thread of its own and knows how it is going."""

    def __init__(self, database: Path, library: Path, jobs: int) -> None:
        self.database = database
        self.library = library
        self.jobs = jobs
        self.state = ScanState()
        # Why no album.toml can be written, None if it can.
        self.read_only: str | None = None
        self._update = False
        self._allow_missing = False
        self.finished: Callable[[], None] = lambda: None
        self._lock = threading.Lock()
        self._worker = Worker("scan", self._run, lambda: self.state.running)

    def check(self) -> None:
        """Find out whether album.toml files can be written."""
        self.read_only = why_read_only(self.library)

    def start(self, *, update: bool = False, allow_missing: bool = False) -> bool:
        """Return False if a scan is running already. With update, the album.toml files
        are brought up to date before the library is read."""
        with self._lock:
            if self.state.running:
                return False
            self._update = update
            self._allow_missing = allow_missing
            before = self.state
            self.state = before.model_copy(
                update={"running": True, "step": "starting", "done": 0, "total": 0}
            )
            try:
                self._worker.start()
            except RuntimeError:  # there is no room for another thread
                self.state = before
                raise
        return True

    def _progress(self, step: str, done: int, total: int) -> None:
        self.state = self.state.model_copy(
            update={"step": step, "done": done, "total": total}
        )

    def _run(self) -> None:
        state = ScanState()
        problems: list[Problem] = []
        try:
            self.check()
            if self._update:
                state.updated = Updated()
                self._describe(state.updated, problems)
            result = self._scan(self._progress)
            self.finished()
            log.info("%s", result.verdict())
            problems += [Problem(where=w, what=what) for w, what in result.problems]
            state.undescribed = result.undescribed[:SHOWN_PROBLEMS]
        except (ScanRefused, OSError, sqlite3.Error, catalog.CatalogError) as e:
            log.error("scan stopped: %s", e)
            state.error = str(e)
            state.missing = e.gone if isinstance(e, ScanRefused) else 0
        except BaseException as e:
            state.error = f"{type(e).__name__}: {e}"
            raise
        finally:
            state.problem_count = len(problems)
            state.problems = problems[:SHOWN_PROBLEMS]
            state.finished = datetime.now().astimezone()
            self.state = state

    def _describe(self, updated: Updated, problems: list[Problem]) -> None:
        """Write the album.toml files. Most problems with them are left to the scan, which
        finds the same ones."""
        changes = describe(self.library, jobs=self.jobs, progress=self._progress)
        for change in changes:
            for doubt in change.doubts:
                log.warning("%s: %s", change.folder, doubt)
                problems.append(Problem(where=str(change.folder), what=doubt))
        writes = [c for c in changes if c.writes]
        for i, change in enumerate(writes):
            self._progress(f"writing {NAME} files", i, len(writes))
            try:
                save(change, self.library)
            except OSError as e:
                what = f"{NAME} could not be written: {e.strerror or e}"
                log.error("%s: %s", change.folder, what)
                problems.append(Problem(where=str(change.folder), what=what))
                continue
            if change.new:
                updated.new += 1
            else:
                updated.changed += 1
        log.info("%s: %d new, %d changed", NAME, updated.new, updated.changed)

    def _scan(self, progress: Progress) -> Result:
        with contextlib.closing(catalog.connect(self.database)) as con:
            return scan(
                con,
                self.library,
                allow_missing=self._allow_missing,
                jobs=self.jobs,
                progress=progress,
            )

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
