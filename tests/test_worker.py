import logging
import threading
import time

import pytest

from cortege.worker import Worker


@pytest.fixture(autouse=True)
def short_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)


def wait(worker: Worker) -> None:
    until = time.monotonic() + 5
    while worker.running:
        assert time.monotonic() < until, "the worker does not end"
        time.sleep(0.005)


def test_works_while_it_is_wanted() -> None:
    todo = [1, 2, 3]
    done: list[int] = []
    worker = Worker("test", lambda: done.append(todo.pop()), lambda: bool(todo))
    worker.start()
    wait(worker)
    assert done == [3, 2, 1]
    todo.append(4)
    worker.start()
    wait(worker)
    assert done == [3, 2, 1, 4]


def test_nothing_is_lost_while_it_ends() -> None:
    todo: list[int] = []
    done: list[int] = []
    worker = Worker("test", lambda: done.append(todo.pop()), lambda: bool(todo))
    for i in range(2000):
        todo.append(i)
        worker.start()
    wait(worker)
    assert sorted(done) == list(range(2000))


def test_goes_on_after_an_error(caplog: pytest.LogCaptureFixture) -> None:
    results = [None, KeyError("b"), ValueError("a"), ValueError("a")]

    def work() -> None:
        if error := results.pop():
            raise error

    worker = Worker("test", work, lambda: bool(results))
    worker.start()
    wait(worker)
    assert not results
    assert [r.message for r in caplog.records] == [
        "test: ValueError: a",
        "test: ValueError: a",
        "test: KeyError: 'b'",
    ]
    # Where it comes from is told once.
    assert [bool(r.exc_info) for r in caplog.records] == [True, False, True]
    assert {r.levelno for r in caplog.records} == {logging.ERROR}


def test_can_be_started_when_a_thread_could_not(monkeypatch: pytest.MonkeyPatch) -> None:
    done = threading.Event()
    worker = Worker("test", done.set, lambda: not done.is_set())
    with monkeypatch.context() as patch:

        def refuse(_: threading.Thread) -> None:
            raise RuntimeError("can't start new thread")

        patch.setattr(threading.Thread, "start", refuse)
        with pytest.raises(RuntimeError):
            worker.start()
    worker.start()
    assert done.wait(5)


def test_stop_ends_a_pause() -> None:
    begun = threading.Event()

    def work() -> None:
        begun.set()
        worker.pause(60)

    worker = Worker("test", work)
    worker.start()
    assert begun.wait(5)
    begin = time.monotonic()
    worker.stop()
    assert time.monotonic() - begin < 2
    assert not worker.running
    worker.start()
    assert not worker.running
