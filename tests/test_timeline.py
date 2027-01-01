import random
import sqlite3
from pathlib import Path

import pytest
from conftest import Library

from cortege import catalog, stations
from cortege.clips import Clip
from cortege.levels import Levels, store
from cortege.playlist import END, START, Edge, Node, Playlist
from cortege.segue import Blending
from cortege.stations import Channel
from cortege.timeline import AHEAD, LEAD, Timeline

NOW = 1_800_000_000.0


@pytest.fixture
def filled(library: Library) -> Library:
    """Two albums; every track is 100 seconds long."""
    library.add("Band/One", "a", ["A1", "A2", "A3"])
    library.add("Band/Two", "b", ["B1", "B2"], title="Two")
    library.scan()
    return library


def on_air(library: Library, *tracks: str, now: float = NOW) -> Timeline:
    playlist = stations.in_order(tracks)
    id = stations.save_playlist(library.con, "p", playlist, replace=True)
    if not stations.channels(library.con):
        stations.add_channel(library.con, "C", id)
    return tune(library.con, now)


def tune(con: sqlite3.Connection, now: float = NOW) -> Timeline:
    timeline = Timeline(stations.channels(con)[0], random.Random(1))
    timeline.load(con, now)
    return timeline


def tracks(timeline: Timeline, now: float = NOW, after: int = 3) -> list[str]:
    return [p.track for p in timeline.around(now, 0, after)]


def test_plays_follow_each_other_and_repeat(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1")
    plays = timeline.around(NOW, 0, 3)
    assert [p.track for p in plays] == ["a/1", "b/1", "a/1", "b/1"]
    assert plays[0].start == NOW - LEAD
    assert all(p.end == q.start for p, q in zip(plays, plays[1:], strict=False))
    assert timeline.around(NOW, 0, 99)[-1].end >= NOW + AHEAD


def test_goes_on_after_a_restart(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1", "a/3")
    timeline.store(filled.con, NOW + 80)
    again = tune(filled.con, NOW + 90)
    assert tracks(again, NOW + 90) == ["b/1", "a/3", "a/1", "b/1"]
    assert again.around(NOW + 90, 0, 0)[0].start == NOW - LEAD + 100
    # Nothing is written twice.
    again.store(filled.con, NOW + 90)
    assert filled.con.execute("SELECT count(*) FROM play").fetchone()[0] == 2


def test_begins_anew_after_a_long_break(filled: Library) -> None:
    on_air(filled, "a/1", "b/1").store(filled.con, NOW)
    later = NOW + 86_400
    again = tune(filled.con, later)
    assert again.around(later, 0, 0)[0].start == later - LEAD


def test_tracks_that_are_gone_are_left_out(filled: Library) -> None:
    filled.con.execute("UPDATE track SET missing = 1 WHERE title = 'A2'")
    timeline = on_air(filled, "a/1", "a/2", "x/9", "b/1")
    assert tracks(timeline) == ["a/1", "b/1", "a/1", "b/1"]


def test_nothing_playable(filled: Library) -> None:
    timeline = on_air(filled, "x/1")
    assert timeline.around(NOW, 5, 5) == []
    assert timeline.at(NOW) is None


def test_length_is_corrected(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1")
    first, second, third = timeline.around(NOW, 0, 2)
    timeline.finished(first, 98.0)
    assert (second.start, third.start) == (first.start + 98, first.start + 198)
    # A second stream has cut into the track and gets a slightly different length.
    timeline.finished(first, 98.1)
    assert second.start == first.start + 98
    timeline.finished(second, 2.0, failed=True)
    assert third.start == first.start + 100
    timeline.store(filled.con, NOW + 99)
    rows = filled.con.execute("SELECT duration, failed FROM play ORDER BY start")
    assert [tuple(r) for r in rows] == [(98.0, 0), (2.0, 1), (100.0, 0)]


def test_gain(filled: Library) -> None:
    """The album gain is for neighbours on the same album."""
    timeline = on_air(filled, "a/1", "a/2", "b/1", "a/3", "b/2")
    gains = [p.gain for p in timeline.around(NOW, 0, 4)]
    assert gains == [-4.0, -4.0, -5.0, -5.0, -5.0]
    filled.con.execute("UPDATE track SET track_gain = 9, track_peak = 0.5")
    assert on_air(filled, "a/1", "b/1").around(NOW, 0, 0)[0].gain == pytest.approx(
        6.02, abs=0.01
    )
    filled.con.execute("UPDATE track SET track_gain = NULL")
    assert on_air(filled, "a/1", "b/1").around(NOW, 0, 0)[0].gain == -6.0


def test_planned_plays_take_over_new_tags(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "a/2", "b/1", "a/3", "b/2")
    planned = timeline.around(NOW, 0, 4)
    before = [(p.label, p.gain) for p in planned]
    timeline.refresh(filled.con, NOW)
    assert [(p.label, p.gain) for p in planned] == before
    filled.con.execute(
        "UPDATE track SET title = 'New ' || title, track_gain = -9, album_gain = -8"
    )
    timeline.refresh(filled.con, NOW)
    # The first one is heard already. The second one is still beside it on the album.
    assert [p.gain for p in planned] == [-4, -8, -9, -9, -9]
    labels = [p.label for p in planned]
    assert labels[0] == "Band - A1"
    assert labels[1:] == [
        "Band - New A2",
        "Band - New B1",
        "Band - New A3",
        "Band - New B2",
    ]


def test_clip_does_not_change_the_gain_of_the_tracks_beside_it(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "a/2", "b/1")
    timeline.insert(Clip(1, "News", 10.0, 3.0), NOW)
    plays = timeline.around(NOW, 0, 3)
    assert [p.track for p in plays] == ["a/1", "/1", "a/2", "b/1"]
    timeline.refresh(filled.con, NOW)
    assert [(p.label, p.gain) for p in plays] == [
        ("Band - A1", -4), ("News", 3), ("Band - A2", -4), ("Band - B1", -5)
    ]  # fmt: skip


def test_changed_playlist_goes_on_after_the_current_track(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "a/2", "a/3")
    nodes = [Node("1", "a/1"), Node("9", "b/2")]
    changed = Playlist(nodes, [Edge(START, "1"), Edge("1", "9"), Edge("9", END)])
    stations.save_playlist(filled.con, "p", changed, replace=True)
    timeline.replace(filled.con, stations.channels(filled.con)[0], NOW)
    assert tracks(timeline) == ["a/1", "b/2", "a/1", "b/2"]


def test_another_playlist_begins_at_its_start(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "a/2", "a/3")
    other = stations.save_playlist(filled.con, "q", stations.in_order(["b/1", "b/2"]))
    timeline.replace(filled.con, Channel("c", "C", other, ""), NOW)
    assert tracks(timeline) == ["a/1", "b/1", "b/2", "b/1"]


def test_memory_does_not_grow(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1")
    for now in range(int(NOW), int(NOW) + 20_000, 60):
        timeline.fill(now)
        timeline.store(filled.con, now)
    assert len(timeline.around(NOW + 20_000, 999, 999)) < 40


def test_paths(filled: Library, tmp_path: Path) -> None:
    lines = [
        "#EXTM3U",
        "",
        "Band/One/01 A1.flac",
        f"{filled.root}/Band/Two/02 B2.flac",
        "x",
    ]
    assert stations.find_paths(filled.con, filled.root, lines) == (["a/1", "b/2"], ["x"])


def test_channel_id(filled: Library) -> None:
    id = stations.save_playlist(filled.con, "p", stations.in_order(["a/1"]))
    assert stations.add_channel(filled.con, "Früh & spät", id) == "fruh-spat"
    with pytest.raises(stations.Conflict, match="address"):
        stations.add_channel(filled.con, "Fruh Spat", id)
    with pytest.raises(stations.StationError, match="no letter"):
        stations.add_channel(filled.con, "!!", id)
    with pytest.raises(stations.StationError, match="already"):
        stations.save_playlist(filled.con, "p", stations.in_order(["a/1"]))


def outer(library: Library, inner: int) -> Playlist:
    return Playlist(
        [Node("x", "a/1"), Node("p", playlist=inner), Node("y", "a/3")],
        [Edge(START, "x"), Edge("x", "p"), Edge("p", "y"), Edge("y", END)],
    )


def test_playlist_in_a_playlist(filled: Library) -> None:
    inner = stations.save_playlist(filled.con, "in", stations.in_order(["b/1", "b/2"]))
    id = stations.save_playlist(filled.con, "out", outer(filled, inner))
    stations.add_channel(filled.con, "C", id)
    timeline = tune(filled.con)
    assert tracks(timeline) == ["a/1", "b/1", "b/2", "a/3"]
    timeline.store(filled.con, NOW + 80)
    timeline = tune(filled.con, NOW + 90)
    assert tracks(timeline, NOW + 90) == ["b/1", "b/2", "a/3", "a/1"]

    # A change of the inner playlist is one of the channel.
    [before] = stations.channels(filled.con)
    changed = stations.in_order(["b/1", "a/2"])
    stations.save_playlist(filled.con, "in", changed, replace=True)
    [after] = stations.channels(filled.con)
    assert before.changed < after.changed and after.parts == {inner, id}
    timeline.replace(filled.con, after, NOW + 90)
    assert tracks(timeline, NOW + 90) == ["b/1", "a/2", "a/3", "a/1"]


def test_playlist_cannot_contain_itself(filled: Library) -> None:
    inner = stations.save_playlist(filled.con, "in", stations.in_order(["b/1"]))
    id = stations.save_playlist(filled.con, "out", outer(filled, inner))
    with pytest.raises(stations.StationError, match="out cannot be part"):
        stations.save_playlist(filled.con, "in", outer(filled, id), replace=True)
    with pytest.raises(stations.StationError, match="itself"):
        stations.save_playlist(filled.con, "in", outer(filled, inner), replace=True)
    # Nothing of it is stored.
    assert tracks_of(filled, inner) == ["b/1"]
    with pytest.raises(stations.Conflict, match="part of out"):
        stations.delete_playlist(filled.con, inner)
    stations.delete_playlist(filled.con, id)
    stations.delete_playlist(filled.con, inner)


def tracks_of(library: Library, id: int) -> list[str]:
    return stations.load_nested(library.con, id).tracks()


@pytest.fixture
def measured(filled: Library) -> Library:
    """All tracks have 2 seconds of silence before the sound and 5 after it."""
    levels = Levels(100.0, -12.0, 2.0, 95.0, (-12.0,), (-12.0,))
    for album in "ab":
        for row in catalog.tracks(filled.con, album):
            store(filled.con, row, levels)
    return filled


def times(
    timeline: Timeline, now: float = NOW, after: int = 3
) -> list[tuple[float, ...]]:
    """Start, first and last second of the file for some plays."""
    return [
        (p.start - NOW + LEAD, p.skip, p.skip + p.duration)
        for p in timeline.around(now, 0, after)
    ]


def test_silence_between_tracks_is_left_out(measured: Library) -> None:
    timeline = on_air(measured, "a/1", "b/1", "b/2")
    # B2 comes right after B1 on their album, so nothing is left out there.
    assert times(timeline) == [(0, 0, 95), (95, 2, 100), (193, 0, 95), (288, 2, 95)]
    timeline.store(measured.con, NOW + 80)
    assert times(tune(measured.con, NOW + 80), NOW + 80) == times(timeline, NOW + 80)


@pytest.fixture
def fading(filled: Library) -> Library:
    """All tracks are quiet in their last 6 seconds."""
    tail = (*[-12.0] * 10, *[-30.0] * 60)
    levels = Levels(100.0, -12.0, 0.0, 100.0, (-12.0,), tail)
    for album in "ab":
        for row in catalog.tracks(filled.con, album):
            store(filled.con, row, levels)
    return filled


def test_plays_overlap(fading: Library) -> None:
    timeline = on_air(fading, "a/1", "b/1", "b/2")
    first, second, third, fourth = timeline.around(NOW, 0, 3)
    starts = [p.start - first.start for p in (second, third, fourth)]
    assert starts == [94, 194, 288]
    assert {p.duration for p in (first, second, third)} == {100}
    during = second.start + 1
    assert timeline.at(during) is second
    assert timeline.around(during, 1, 0) == [first, second]
    assert timeline.sounding(during) == [first, second]
    assert timeline.sounding(second.start - 1) == [first]
    # Both are there after a restart, and what comes is the same.
    timeline.store(fading.con, during)
    again = tune(fading.con, during)
    assert [p.track for p in again.sounding(during)] == ["a/1", "b/1"]
    assert times(again, during) == times(timeline, during)


def test_measured_while_on_air(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1", "a/3", "b/2")
    first, second, third, fourth = timeline.around(NOW, 0, 3)
    planned = [p.track for p in timeline.all()]
    levels = Levels(100.0, -12.0, 0.0, 100.0, (-12.0,), (-12.0,) * 10 + (-30.0,) * 60)
    for album in "ab":
        for row in catalog.tracks(filled.con, album):
            store(filled.con, row, levels)
    timeline.refresh(filled.con, second.start - 1)
    # The second one is too near to be changed.
    starts = [p.start - first.start for p in (second, third, fourth)]
    assert starts == [100, 200, 294]
    assert [p.track for p in timeline.all()] == planned


def test_other_blending_while_on_air(fading: Library) -> None:
    timeline = on_air(fading, "a/1", "b/1", "a/3", "b/2")
    timeline.fill(NOW)
    first, second, third = timeline.around(NOW, 0, 2)
    planned = [p.track for p in timeline.all()]
    channel = stations.channels(fading.con)[0]

    def change(blending: Blending, now: float) -> None:
        stations.set_blend(fading.con, channel.playlist, blending)
        timeline.update(stations.channels(fading.con)[0], now)

    # During an overlap: what is heard already stays, the next change is another one.
    before = (first.start, first.end, second.start)
    change(Blending.OFF, second.start + 1)
    assert (first.start, first.end, second.start) == before
    assert third.start == second.start + 100
    assert [p.track for p in timeline.all()] == planned
    change(Blending.NORMAL, second.start + 1)
    assert third.start == second.start + 94
    # Too late for the third, which a stream may have already.
    change(Blending.OFF, third.start - 1)
    assert third.start == second.start + 94
    assert tune(fading.con, NOW)._blending is Blending.OFF


def test_blending_of_the_outer_playlist_counts(fading: Library) -> None:
    con = fading.con
    inner = stations.save_playlist(con, "inner", stations.in_order(["b/1", "a/3"]))
    stations.set_blend(con, inner, Blending.OFF)
    graph = Playlist(
        [Node("1", "a/1"), Node("2", playlist=inner)],
        [Edge(START, "1"), Edge("1", "2"), Edge("2", END)],
    )
    stations.add_channel(con, "C", stations.save_playlist(con, "p", graph))
    plays = tune(con).around(NOW, 0, 2)
    assert [p.track for p in plays] == ["a/1", "b/1", "a/3"]
    assert [p.start - plays[0].start for p in plays] == [0, 94, 188]


def test_a_play_that_is_heard_does_not_move(fading: Library) -> None:
    timeline = on_air(fading, "a/1", "b/1")
    first, second, third = timeline.around(NOW, 0, 2)
    timeline.finished(first, 97.0)
    assert (first.duration, second.start - first.start) == (97, 94)
    timeline.finished(second, 50.0)
    assert third.start - second.start == 50


def test_no_announcement_over_music_when_a_file_is_missing(fading: Library) -> None:
    timeline = on_air(fading, "a/1", "b/1", "b/2")
    first, second = timeline.around(NOW, 0, 1)
    clip = timeline.insert(Clip(1, "News", 5.0, 0.0), second.start + 1)
    assert clip
    timeline.finished(second, 2.0, failed=True)
    assert clip.start == second.end == first.end
    # Another stream finds the same.
    timeline.finished(second, 2.0, failed=True)
    assert clip.start == second.end == first.end


def test_overlap_does_not_begin_in_what_was_played(fading: Library) -> None:
    timeline = on_air(fading, "b/1", "b/2")
    start = timeline.around(NOW, 0, 0)[0].start
    channel = stations.channels(fading.con)[0]
    other = stations.save_playlist(fading.con, "q", stations.in_order(["a/1"]))
    timeline.replace(fading.con, Channel(channel.id, "C", other, ""), start + 87)
    assert timeline.around(NOW, 0, 1)[1].start == start + 97


def test_end_that_was_played_already(measured: Library) -> None:
    """The playlist is changed when the current track is about to end."""
    timeline = on_air(measured, "b/1", "b/2")
    channel = stations.channels(measured.con)[0]
    other = stations.save_playlist(measured.con, "q", stations.in_order(["a/1"]))
    channel = Channel(channel.id, "C", other, "")
    # The end of B1 would be at 95. Streams have the sound up to there and more.
    timeline.replace(measured.con, channel, NOW - LEAD + 88)
    assert times(timeline, after=1) == [(0, 0, 100), (100, 2, 95)]
    timeline = on_air(measured, "b/1", "b/2")
    timeline.replace(measured.con, channel, NOW - LEAD + 80)
    assert times(timeline, after=1) == [(0, 0, 95), (95, 2, 95)]


def test_clip_between_tracks(measured: Library) -> None:
    timeline = on_air(measured, "b/1", "b/2")
    row = measured.con.execute(
        "INSERT INTO clip (name, duration, gain) VALUES ('News', 10, 0)"
    )
    clip = Clip(row.lastrowid or 0, "News", 10.0, 0.0)
    before = times(timeline)
    assert timeline.insert(clip, NOW)
    assert times(timeline, after=2) == [(0, 0, 95), (95, 0, 10), (105, 2, 95)]
    timeline.withdraw(clip.track, NOW)
    assert times(timeline) == before


def test_file_that_is_shorter_than_measured(measured: Library) -> None:
    timeline = on_air(measured, "a/1", "b/1")
    first, second = timeline.around(NOW, 0, 1)
    timeline.finished(first, 95.0)
    assert second.start == first.start + 95
    timeline.finished(second, 40.0)
    third = timeline.around(NOW, 0, 2)[2]
    assert (second.skip, second.duration) == (2, 40)
    assert (third.start, third.skip) == (second.start + 40, 2)


def test_clip_is_played_once_after_the_current_track(filled: Library) -> None:
    timeline = on_air(filled, "a/1", "b/1")
    con = filled.con
    ids = [
        con.execute("INSERT INTO clip (name, duration, gain) VALUES (?, 10, 0)", [name])
        for name in ("News", "Weather", "Mistake")
    ]
    news, weather, mistake = (Clip(c.lastrowid or 0, "x", 10.0, 0.0) for c in ids)
    for clip in (news, weather, mistake):
        assert timeline.insert(clip, NOW)
    assert timeline.withdraw(mistake.track, NOW)
    expected = ["a/1", news.track, weather.track, "b/1", "a/1"]
    assert tracks(timeline, after=4) == expected
    plays = timeline.around(NOW, 0, 9)
    assert all(p.end == q.start for p, q in zip(plays, plays[1:], strict=False))
    assert timeline.places(plays[1]) == []

    # They are kept when the playlist is changed and when the service is restarted.
    nodes = [Node("1", "a/1"), Node("9", "b/2")]
    changed = Playlist(nodes, [Edge(START, "1"), Edge("1", "9"), Edge("9", END)])
    stations.save_playlist(con, "p", changed, replace=True)
    timeline.replace(con, stations.channels(con)[0], NOW)
    expected = ["a/1", news.track, weather.track, "b/2", "a/1"]
    assert tracks(timeline, after=4) == expected
    timeline.store(con, NOW)
    timeline = tune(con)
    assert tracks(timeline, after=4) == expected
    assert timeline.around(NOW, 0, 1)[1].label == "News"

    # A change during a clip goes on after the track before it.
    during = timeline.around(NOW, 0, 1)[1].start + 1
    timeline.replace(con, stations.channels(con)[0], during)
    assert tracks(timeline, during) == [news.track, weather.track, "b/2", "a/1"]
    timeline.store(con, during)
    assert tracks(tune(con, during), during)[0] == news.track
    assert not timeline.withdraw(news.track, during)


def test_clip_needs_a_channel_that_plays(filled: Library) -> None:
    assert on_air(filled, "x/1").insert(Clip(1, "News", 10.0, 0.0), NOW) is None
