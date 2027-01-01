import pytest
from conftest import Library

from cortege import stations
from cortege.segue import Blending


def test_track_rows(library: Library) -> None:
    library.add("Band/One", "a", ["A1", "A2"], title="One", date="1990")
    library.add("Band/Two", "b", ["B1"], title="Two")
    library.scan()
    library.con.execute("UPDATE track SET id = '1/2' WHERE album = 'a' AND id = '2'")
    library.con.execute("UPDATE album SET gone = 1 WHERE id = 'b'")
    wanted = ["b/1", "a/1", "a/1/2", "a/1", "a/2", "x/1", "/1", "a", ""]
    queries: list[str] = []
    library.con.set_trace_callback(queries.append)
    rows = stations.track_rows(library.con, wanted)
    library.con.set_trace_callback(None)
    assert {
        ref: (r["title"], r["album_title"], r["gone"]) for ref, r in rows.items()
    } == {
        "a/1": ("A1", "One", 0),
        "a/1/2": ("A2", "One", 0),
        "b/1": ("B1", "Two", 1),
    }
    assert rows["a/1"]["album_year"] == 1990
    # A playlist can have thousands of tracks.
    assert len(queries) == 1
    assert stations.track_rows(library.con, []) == {}


def test_stored_playlists(library: Library) -> None:
    con = library.con
    evening = stations.save_playlist(con, "Evening", stations.in_order(["a/1"]))
    night = stations.save_playlist(con, "Night", stations.empty())
    stations.set_blend(con, night, Blending.TIGHT)
    stations.set_icon(con, night, b"png")
    found = {p.name: p for p in stations.playlists(con)}
    assert found == {
        "Evening": stations.playlist(con, evening),
        "Night": stations.playlist(con, night),
    }
    first, second = found["Evening"], found["Night"]
    assert (first.blend, first.icon) == (Blending.NORMAL, None)
    assert second.blend is Blending.TIGHT
    assert second.icon and stations.icon(con, night, second.icon) == b"png"
    assert stations.from_json(first.graph).nodes["1"].track == "a/1"
    with pytest.raises(stations.NotFound):
        stations.playlist(con, 99)
