import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import Library

from cortege import catalog, stations
from cortege import levels as levels_module
from cortege.albumfile import NAME
from cortege.levels import Levels, NotMeasured, Silence, unpack
from cortege.meter import Meter
from cortege.playlist import END, START, Edge, Node, Playlist

LEVELS = Levels(100.0, -12.0, 0.5, 98.0, (-12.0,), (-20.5,), Silence(40.0, 7.0))


class Measured:
    def __init__(self) -> None:
        self.files: list[str] = []
        self.broken: set[str] = set()
        self.refused: set[str] = set()

    def __call__(self, path: Path, wanted: Callable[[], bool]) -> Levels:
        self.files.append(path.name)
        if path.name in self.broken:
            raise NotMeasured("broken")
        if path.name in self.refused:
            raise BlockingIOError("no process can be started")
        return LEVELS


@pytest.fixture
def measured() -> Measured:
    return Measured()


def run(library: Library, measured: Measured, meter: Meter | None = None) -> Meter:
    measured.files.clear()
    meter = meter or Meter(library.data / catalog.NAME, library.root, 1, measured)
    meter.start()
    wait(meter)
    return meter


def wait(meter: Meter) -> None:
    for _ in range(500):
        if not meter._worker.running:
            return
        time.sleep(0.01)
    raise AssertionError("the meter does not end")


def test_measures_once(library: Library, measured: Measured) -> None:
    library.add("Band/Album", "a")
    library.scan()
    meter = run(library, measured)
    assert measured.files == ["01 One.flac", "02 Two.flac"]
    state = meter.state
    assert (state.running, state.done, state.total, state.failed) == (False, 2, 2, 0)
    row = library.con.execute("SELECT * FROM level WHERE track = '1'").fetchone()
    assert (row["duration"], row["loudness"]) == (100, -12)
    assert (row["first"], row["last"]) == (0.5, 98)
    assert (unpack(row["head"]), unpack(row["tail"])) == ((-12,), (-20.5,))
    assert (row["silence_start"], row["silence"]) == (40, 7)
    run(library, measured)
    assert measured.files == []


def test_silence_of_a_track(library: Library, measured: Measured) -> None:
    folder = library.add("Band/Album", "a", ["One"])
    library.scan()

    def silences() -> list[float | None]:
        found = catalog.find_tracks(library.con, catalog.Filter(), None, 0, 10)[1]
        rows = [*catalog.tracks(library.con, "a"), *found]
        rows += stations.track_rows(library.con, ["a/1"]).values()
        return [row["silence"] for row in rows]

    assert silences() == [None] * 3
    run(library, measured)
    assert silences() == [7.0] * 3
    (folder / "01 One.flac").write_bytes(b"another recording")
    library.scan()
    assert silences() == [None] * 3


def test_replaced_file_is_measured_again(library: Library, measured: Measured) -> None:
    folder = library.add("Band/Album", "a")
    library.scan()
    run(library, measured)
    (folder / "02 Two.flac").write_bytes(b"another recording")
    library.scan()
    assert run(library, measured).state.done == 2
    assert measured.files == ["02 Two.flac"]


def test_changed_album_file_keeps_the_levels(
    library: Library, measured: Measured
) -> None:
    path = library.add("Band/Album", "a") / NAME
    library.scan()
    run(library, measured)
    path.write_text(path.read_text().replace("Album", "Another title"))
    library.scan()
    run(library, measured)
    assert measured.files == []


def test_new_version_measures_again(
    library: Library, measured: Measured, monkeypatch: pytest.MonkeyPatch
) -> None:
    library.add("Band/Album", "a")
    library.scan()
    run(library, measured)
    for module in ("levels", "meter"):
        monkeypatch.setattr(f"cortege.{module}.VERSION", 99)
    run(library, measured)
    assert len(measured.files) == 2


def test_broken_file_is_tried_once(library: Library, measured: Measured) -> None:
    folder = library.add("Band/Album", "a")
    library.scan()
    measured.broken = {"01 One.flac"}
    meter = run(library, measured)
    assert (meter.state.done, meter.state.failed) == (1, 1)
    run(library, measured, meter)
    assert measured.files == []
    (folder / "01 One.flac").write_bytes(b"repaired")
    measured.broken = set()
    library.scan()
    run(library, measured, meter)
    assert measured.files == ["01 One.flac"]


def test_goes_on_after_an_error_of_the_system(
    library: Library, measured: Measured
) -> None:
    library.add("Band/Album", "a")
    library.scan()
    measured.refused = {"01 One.flac"}
    meter = run(library, measured)
    assert (meter.state.done, meter.state.failed) == (1, 1)
    measured.refused = set()
    state = run(library, measured, meter).state
    assert measured.files == ["01 One.flac"]
    assert (state.done, state.failed) == (2, 0)


def test_goes_on_when_the_database_was_busy(
    library: Library, measured: Measured, monkeypatch: pytest.MonkeyPatch
) -> None:
    library.add("Band/Album", "a")
    library.scan()
    errors = [sqlite3.OperationalError("database is locked")]

    def store(con: sqlite3.Connection, row: sqlite3.Row, levels: Levels) -> None:
        if errors:
            raise errors.pop()
        levels_module.store(con, row, levels)

    monkeypatch.setattr("cortege.meter.store", store)
    monkeypatch.setattr("cortege.meter.RETRY", 0.01)
    assert run(library, measured).state.done == 2


def test_can_be_started_again_after_a_bug(
    library: Library, measured: Measured, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)
    library.add("Band/Album", "a")
    library.scan()
    meter = Meter(library.data / catalog.NAME, library.root, 1, measured)
    work = meter._work

    def bug() -> None:
        raise RuntimeError

    meter._work = bug
    run(library, measured, meter)
    meter._work = work
    assert run(library, measured, meter).state.done == 2


def test_missing_file_does_not_stop_it(library: Library, measured: Measured) -> None:
    folder = library.add("Band/Album", "a")
    library.scan()
    (folder / "01 One.flac").unlink()
    assert run(library, measured).state.done == 1


def test_file_that_is_back_is_measured(library: Library, measured: Measured) -> None:
    folder = library.add("Band/Album", "a")
    library.add("Band/Other", "b", ["B"], title="Other")
    library.scan()
    away = folder.rename(library.data / "away")
    meter = run(library, measured)
    assert (meter.state.done, meter.state.failed) == (1, 2)
    away.rename(folder)
    assert run(library, measured, meter).state.done == 3


def test_library_is_away_for_a_moment(
    library: Library, measured: Measured, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in "abc":
        library.add(f"Band/{name}", name, [name] * 3, title=name)
    library.scan()
    away = library.root.rename(library.data / "away")
    library.root.mkdir()
    monkeypatch.setattr("cortege.meter.BATCH", 2)
    monkeypatch.setattr("cortege.meter.RETRY", 0.3)
    meter = Meter(library.data / catalog.NAME, library.root, 1, measured)
    meter.start()
    time.sleep(0.15)
    assert (meter.state.running, meter.state.failed) == (False, 2)
    library.root.rmdir()
    away.rename(library.root)
    wait(meter)
    assert (meter.state.done, meter.state.failed) == (9, 0)


def test_what_is_on_air_comes_first(library: Library, measured: Measured) -> None:
    for name in "abcd":
        library.add(f"Band/{name}", name, [name], title=name)
    library.scan()

    def playlist(name: str, node: Node) -> int:
        edges = [Edge(START, "1"), Edge("1", END)]
        return stations.save_playlist(library.con, name, Playlist([node], edges))

    inner = playlist("Inner", Node("1", "d/1"))
    playlist("Not on air", Node("1", "c/1"))
    stations.put_on_air(library.con, playlist("Outer", Node("1", playlist=inner)))
    run(library, measured)
    assert measured.files == ["01 d.flac", "01 c.flac", "01 a.flac", "01 b.flac"]


def test_ends_at_once(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    library.add("Band/Album", "a")
    library.scan()
    monkeypatch.setattr("cortege.levels.measuring", lambda _: ["sleep", "20"])
    meter = Meter(library.data / catalog.NAME, library.root, 2)
    meter.start()
    time.sleep(0.3)
    begin = time.monotonic()
    meter.stop()
    assert time.monotonic() - begin < 2
    wait(meter)
    assert (meter.state.running, meter.state.failed) == (False, 0)


def test_goes_on_after_a_restart(library: Library, measured: Measured) -> None:
    library.add("Band/Album", "a", ["One", "Two", "Three"])
    library.scan()
    second, stopped = threading.Event(), threading.Event()

    def slow(path: Path, wanted: Callable[[], bool]) -> Levels:
        if path.name == "02 Two.flac":
            second.set()
            stopped.wait(5)
        return measured(path, wanted)

    meter = Meter(library.data / catalog.NAME, library.root, 1, slow)
    meter.start()
    assert second.wait(5)
    threading.Timer(0.1, stopped.set).start()
    meter.stop()
    wait(meter)
    assert not meter.state.running
    run(library, measured)
    assert measured.files == ["02 Two.flac", "03 Three.flac"]
