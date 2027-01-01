"""Work that goes on in the background, in a thread of its own."""

import logging
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

PAUSE = 1.0  # seconds after an error


class Worker:
    """Calls work() in a thread of its own, again and again while wanted() is true.

    An exception from work() does not end that: it is logged, and after a pause work() is
    called again if it is still wanted. Without this, one error that nobody thought of would
    stop the work until the service is restarted.

    The thread ends when the work is not wanted any more, and start() begins a new one.
    Whoever makes wanted() true has to call start() after that, not before. Then the work is
    done in any case, also if the thread is just about to end. wanted() is called with a lock
    held, so it must neither wait nor call the worker.
    """

    def __init__(
        self,
        name: str,
        work: Callable[[], None],
        wanted: Callable[[], bool] = lambda: True,
    ) -> None:
        self.name = name
        self._work = work
        self._wanted = wanted
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._reported: dict[str, str] = {}

    @property
    def running(self) -> bool:
        return self._thread is not None

    @property
    def stopping(self) -> bool:
        """Whether work() should come to an end."""
        return self._stopping.is_set()

    def start(self) -> None:
        """Begin, unless the thread is running already or the worker was stopped."""
        with self._lock:
            if self._thread is None and not self.stopping:
                thread = threading.Thread(target=self._run, name=self.name, daemon=True)
                thread.start()
                # Not before it has started: if that fails, the next call tries again.
                self._thread = thread

    def end(self) -> None:
        """Ask the work to come to an end, without waiting for it."""
        self._stopping.set()

    def stop(self, timeout: float = 5.0) -> None:
        """End for good, and wait for that, but no longer than the timeout."""
        with self._lock:
            self.end()
            thread = self._thread
        if thread:
            thread.join(timeout)

    def pause(self, seconds: float) -> None:
        """For work(): wait, but not any longer once the worker is stopped."""
        self._stopping.wait(seconds)

    def report(self, where: str, error: Exception) -> None:
        """Log an unexpected exception that is being handled. If it is the same as the last
        one from there, a line is enough: it may come back every second."""
        text = f"{type(error).__name__}: {error}"
        known = self._reported.get(where) == text
        self._reported[where] = text
        log.error("%s: %s", where, text, exc_info=not known)

    def _run(self) -> None:
        while self._goes_on():
            try:
                self._work()
            except Exception as e:  # whatever it is, the work has to go on
                self.report(self.name, e)
                self.pause(PAUSE)

    def _goes_on(self) -> bool:
        with self._lock:
            if self.stopping or not self._wanted():
                self._thread = None
                return False
            return True
