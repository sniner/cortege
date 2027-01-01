import shutil
import threading
import time
from pathlib import Path

import pytest
from conftest import Library

from cortege import catalog
from cortege.albumfile import NAME, AlbumFile
from cortege.scan import Progress, Result
from cortege.scanner import Scanner


@pytest.fixture
def scanner(library: Library, monkeypatch: pytest.MonkeyPatch) -> Scanner:
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)
    library.add("Band/Album", "a")
    return Scanner(library.data / catalog.NAME, library.root, 1)


def run(scanner: Scanner, *, update: bool = False, allow_missing: bool = False) -> None:
    assert scanner.start(update=update, allow_missing=allow_missing)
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


def test_update_enters_new_music_and_reads_it(library: Library, scanner: Scanner) -> None:
    new = library.root / "Band/New"
    new.mkdir()
    (new / "01 Song.flac").touch()
    run(scanner)
    assert scanner.state.undescribed == ["Band/New"] and scanner.state.updated is None
    assert not (new / NAME).exists()
    (library.root / "Band/Album/03 Three.flac").touch()
    run(scanner, update=True)
    updated = scanner.state.updated
    assert updated and (updated.new, updated.changed) == (1, 1)
    assert not scanner.state.undescribed
    assert catalog.totals(library.con).tracks == 4
    run(scanner)
    assert scanner.state.updated is None


def test_update_goes_on_after_a_folder_it_cannot_write_to(
    library: Library, scanner: Scanner, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("New 1", "New 2"):
        (library.root / "Band" / name).mkdir()
        (library.root / "Band" / name / "01 Song.flac").touch()
    save = AlbumFile.save

    def refuse(file: AlbumFile, path: Path) -> None:
        if path.parent.name == "New 1":
            raise PermissionError(13, "Permission denied")
        save(file, path)

    monkeypatch.setattr(AlbumFile, "save", refuse)
    run(scanner, update=True)
    assert scanner.state.updated and scanner.state.updated.new == 1
    first = scanner.state.problems[0]
    assert (first.where, first.what) == (
        "Band/New 1",
        "album.toml could not be written: Permission denied",
    )
    assert scanner.state.undescribed == ["Band/New 1"]


def test_missing_albums_have_to_be_confirmed(library: Library, scanner: Scanner) -> None:
    for i in range(5):
        library.add(f"Band/Album {i}", f"b{i}")
    run(scanner)
    for i in range(5):
        shutil.rmtree(library.root / f"Band/Album {i}")
    run(scanner)
    assert scanner.state.missing == 5 and "5 of 6 albums" in str(scanner.state.error)
    assert catalog.totals(library.con).albums == 6
    run(scanner, allow_missing=True)
    assert not scanner.state.missing and scanner.state.error is None
    assert catalog.totals(library.con).albums == 1
    # This is only for the one time.
    run(scanner)
    assert not scanner._allow_missing
