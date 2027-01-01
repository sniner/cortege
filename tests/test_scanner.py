import threading
import time

import pytest
from conftest import Library

from cortege import catalog
from cortege.scan import Progress, Result
from cortege.scanner import Scanner


@pytest.fixture
def scanner(library: Library, monkeypatch: pytest.MonkeyPatch) -> Scanner:
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)
    library.add("Band/Album", "a")
    return Scanner(library.data / catalog.NAME, library.root, 1)


def run(scanner: Scanner) -> None:
    assert scanner.start()
    until = time.monotonic() + 5
    while scanner.state.running:
        assert time.monotonic() < until, "the scan does not end"
        time.sleep(0.005)


def test_only_one_scan_at_a_time(
    scanner: Scanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    goes_on = threading.Event()

    def slow(_: Progress) -> Result:
        goes_on.wait(5)
        return Result()

    monkeypatch.setattr(scanner, "_scan", slow)
    assert scanner.start()
    assert not scanner.start()
    goes_on.set()


def test_can_be_started_again_after_an_error(
    scanner: Scanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bug(_: Progress) -> Result:
        raise KeyError("x")

    with monkeypatch.context() as patch:
        patch.setattr(scanner, "_scan", bug)
        run(scanner)
    assert scanner.state.error == "KeyError: 'x'"
    run(scanner)
    assert scanner.state.error is None
    # The files are empty, so both cannot be read.
    assert scanner.state.problem_count == 2


def test_can_be_started_again_when_a_thread_could_not(
    scanner: Scanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: threading.Thread) -> None:
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", refuse)
        with pytest.raises(RuntimeError):
            scanner.start()
    assert not scanner.state.running
    run(scanner)
    assert scanner.state.finished
