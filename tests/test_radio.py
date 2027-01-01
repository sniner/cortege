import sqlite3
import time
from collections.abc import Iterator

import pytest
from conftest import Library

from cortege import catalog, stations
from cortege.radio import Radio
from cortege.timeline import Timeline


@pytest.fixture
def radio(library: Library, monkeypatch: pytest.MonkeyPatch) -> Iterator[Radio]:
    """Two channels, each with a track of its own."""
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)
    library.add("Band/One", "a", ["A1", "A2"])
    library.scan()
    for name, track in (("Broken", "a/1"), ("Good", "a/2")):
        playlist = stations.in_order([track])
        id = stations.save_playlist(library.con, name, playlist)
        stations.put_on_air(library.con, id)
    made = Radio(library.data / catalog.NAME, library.root, lambda: None)
    made.start()
    yield made
    made.stop()


def put_on_air(library: Library, name: str) -> None:
    playlist = stations.in_order(["a/1"])
    stations.put_on_air(library.con, stations.save_playlist(library.con, name, playlist))


def test_error_in_one_channel_does_not_stop_the_others(
    library: Library, radio: Radio, monkeypatch: pytest.MonkeyPatch
) -> None:
    fill = Timeline.fill

    def broken(self: Timeline, now: float) -> None:
        if self.channel.id == "broken":
            raise ValueError("total of weights must be finite")
        fill(self, now)

    monkeypatch.setattr(Timeline, "fill", broken)
    library.con.execute("DELETE FROM play")
    for play in radio.stations["good"].timeline.all():
        play.row = None
    begin = time.monotonic()
    put_on_air(library, "New")
    radio.update_now()
    assert time.monotonic() - begin < 2
    assert list(radio.stations) == ["broken", "good", "new"]
    channels = library.con.execute("SELECT DISTINCT channel FROM play").fetchall()
    assert {row["channel"] for row in channels} == {"good", "new"}


@pytest.mark.parametrize("error", [TypeError, sqlite3.OperationalError])
def test_goes_on_after_an_error_of_all_channels(
    library: Library,
    radio: Radio,
    monkeypatch: pytest.MonkeyPatch,
    error: type[Exception],
) -> None:
    tick = radio.tick
    errors = [error("once")]

    def fails_once(con: sqlite3.Connection) -> None:
        if errors:
            raise errors.pop()
        tick(con)

    monkeypatch.setattr(radio, "tick", fails_once)
    put_on_air(library, "New")
    begin = time.monotonic()
    radio.update_now()
    radio.update_now()
    assert time.monotonic() - begin < 2
    assert "new" in radio.stations


def test_nobody_listens_to_a_channel_off_air(library: Library, radio: Radio) -> None:
    def counted() -> list[int]:
        radio.update_now()
        rows = library.con.execute(
            "SELECT listeners FROM audience WHERE channel = 'good' ORDER BY time"
        )
        return [row["listeners"] for row in rows]

    playlist = radio.stations["good"].channel.playlist
    radio.stations["good"].seen("listener")
    assert counted() == [0, 1]
    stations.take_off_air(library.con, playlist)
    assert counted() == [0, 1, 0]
    stations.put_on_air(library.con, playlist)
    assert counted() == [0, 1, 0]


def test_what_was_played_is_stored_at_the_end(library: Library, radio: Radio) -> None:
    library.con.execute("DELETE FROM play")
    for station in radio.stations.values():
        for play in station.timeline.all():
            play.row = None
    radio.stop()
    channels = library.con.execute("SELECT DISTINCT channel FROM play").fetchall()
    assert {row["channel"] for row in channels} == {"broken", "good"}
