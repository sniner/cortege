"""Reading the library while the service runs: at the start, once a day and on request."""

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
from .scan import Progress, Result, ScanRefused, scan
from .worker import Worker

log = logging.getLogger(__name__)

SHOWN_PROBLEMS = 200


class Problem(BaseModel):
    where: str
    what: str


class ScanState(BaseModel):
    running: bool = False
    step: str = ""
    done: int = 0
    total: int = 0
    finished: datetime | None = None
    error: str | None = None  # why the last scan changed nothing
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
        self.finished: Callable[[], None] = lambda: None
        self._lock = threading.Lock()
        self._worker = Worker("scan", self._run, lambda: self.state.running)

    def start(self) -> bool:
        """Return False if a scan is running already."""
        with self._lock:
            if self.state.running:
                return False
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
        try:
            result = self._scan(self._progress)
            self.finished()
            log.info("%s", result.verdict())
            state.problem_count = len(result.problems)
            state.problems = [
                Problem(where=where, what=what)
                for where, what in result.problems[:SHOWN_PROBLEMS]
            ]
            state.undescribed = result.undescribed[:SHOWN_PROBLEMS]
        except (ScanRefused, OSError, sqlite3.Error, catalog.CatalogError) as e:
            log.error("scan stopped: %s", e)
            state.error = str(e)
        except BaseException as e:
            state.error = f"{type(e).__name__}: {e}"
            raise
        finally:
            state.finished = datetime.now().astimezone()
            self.state = state

    def _scan(self, progress: Progress) -> Result:
        with contextlib.closing(catalog.connect(self.database)) as con:
            return scan(con, self.library, jobs=self.jobs, progress=progress)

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
