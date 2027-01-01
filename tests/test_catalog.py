import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import pytest
from conftest import Library

from cortege import catalog
from cortege.albumfile import Track


@pytest.fixture
def filled(library: Library) -> Library:
    add = library.add
    add("Björk/Debut", "a", ["Human Behaviour"], title="Debut", artist=["Björk"],
        date="1993", genres=["Electronic"])  # fmt: skip
    add("AC-DC/Back in Black", "b", ["Hells Bells"], title="Back in Black",
        artist=["AC/DC"], date="1980-07-25", genres=["Hard Rock"])  # fmt: skip
    add("The Band/Stage Fright", "c", ["The Shape I'm In"], title="Stage Fright",
        artist=["The Band"], date="1970", genres=["Rock"])  # fmt: skip
    song = Track("1", "1.flac", "Song", artist=["A Guest"], genres=["Jazz"])
    add("Various/Mixed", "d", title="Mixed", artist=["Various"], tracks=[song])
    library.scan()
    return library


def found(
    library: Library, query: str = "", sort: str | None = None, **wanted: object
) -> list[str]:
    chosen = catalog.Filter(query, **wanted)  # pyright: ignore[reportArgumentType]
    return [r["title"] for r in catalog.find_tracks(library.con, chosen, sort, 0, 10)[1]]


def test_order(filled: Library) -> None:
    assert filled.titles() == ["Back in Black", "Stage Fright", "Debut", "Mixed"]
    assert filled.titles("year")[0] == "Stage Fright"
    assert filled.titles("-year") == ["Debut", "Back in Black", "Stage Fright", "Mixed"]


@pytest.mark.parametrize("query", ["bjork", "BJÖRK deb", "Bjo\u0308rk", "debut"])
def test_search_ignores_case_and_accents(filled: Library, query: str) -> None:
    assert filled.titles(query=query) == ["Debut"]


@pytest.mark.parametrize("query", ['"', "AND", "a* OR", "title:x", "'; --", "(", "-"])
def test_search_takes_any_text(filled: Library, query: str) -> None:
    filled.titles(query=query)
    found(filled, query)


def test_filters(filled: Library) -> None:
    assert filled.titles(genre="Jazz") == ["Mixed"]
    assert filled.titles(artist="A Guest") == ["Mixed"]
    assert filled.titles(first_year=1980, last_year=1989) == ["Back in Black"]
    assert filled.titles(genre="Rock", query="black") == []
    assert catalog.genres(filled.con)["Hard Rock"] == catalog.Count(1, 1)
    assert list(catalog.decades(filled.con)) == ["1970", "1980", "1990"]


def test_find_tracks(filled: Library) -> None:
    assert found(filled, "shape i'm") == ["The Shape I'm In"]
    assert found(filled, "ac/dc bells") == ["Hells Bells"]
    assert found(filled, "guest song") == ["Song"]
    assert found(filled, "!") == []


def test_tracks_without_a_query(filled: Library) -> None:
    """By artist, where the guest counts and not the name of the compilation."""
    by_artist = ["Song", "Hells Bells", "The Shape I'm In", "Human Behaviour"]
    assert found(filled) == by_artist
    assert found(filled, sort="match") == by_artist
    assert found(filled, sort="title") == [
        "Hells Bells", "Human Behaviour", "The Shape I'm In", "Song"
    ]  # fmt: skip


def test_filters_of_tracks(library: Library) -> None:
    """A track with a genre or a year of its own does not have those of the album."""
    tracks = [
        Track("1", "1.flac", "Old", artist=["Band", "Guest"], date="1969-05-01"),
        Track("2", "2.flac", "Other", genres=["Jazz"]),
    ]
    library.add("Band/Album", "a", tracks=tracks, date="1984", genres=["Rock"])
    library.scan()
    assert found(library, genre="Rock") == ["Old"]
    assert found(library, genre="Jazz") == ["Other"]
    assert found(library, first_year=1960, last_year=1969) == ["Old"]
    assert found(library, "band", first_year=1980) == ["Other"]
    assert found(library, sort="-year") == ["Other", "Old"]
    assert found(library, artist="Guest") == ["Old"]
    assert found(library, artist="Band") == ["Other", "Old"]
    assert catalog.genres(library.con) == {
        "Jazz": catalog.Count(1, 1),
        "Rock": catalog.Count(1, 1),
    }
    assert catalog.decades(library.con) == {
        "1960": catalog.Count(0, 1),
        "1980": catalog.Count(1, 1),
    }


def test_failed_commit_does_not_lose_what_is_stored_later(library: Library) -> None:
    con = library.con
    with (
        pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"),
        catalog.transaction(con),
    ):
        con.execute("PRAGMA defer_foreign_keys = ON")  # checked by COMMIT
        con.execute("INSERT INTO album_genre VALUES ('none', 'Rock')")
    assert not con.in_transaction
    library.add("Band/Album", "a")
    library.scan()
    with closing(catalog.connect(library.data / catalog.NAME)) as other:
        assert catalog.album(other, "a")
        assert not other.execute("SELECT * FROM album_genre").fetchall()


def test_full_disk_is_named(library: Library) -> None:
    con = library.con
    pages = con.execute("PRAGMA page_count").fetchone()[0]
    con.execute(f"PRAGMA max_page_count = {pages + 5}")
    with (
        pytest.raises(sqlite3.OperationalError, match="full"),
        catalog.transaction(con),
    ):
        con.execute("INSERT INTO audience VALUES (hex(zeroblob(500000)), 0, 0)")


def test_other_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA user_version = 99")
    con.close()
    with pytest.raises(catalog.CatalogError, match="version 99"):
        catalog.connect(path)


@contextmanager
def older(
    path: Path, version: int, monkeypatch: pytest.MonkeyPatch
) -> Iterator[sqlite3.Connection]:
    """A database as an older cortege has made it."""
    with monkeypatch.context() as before:
        before.setattr(catalog, "VERSION", version)
        before.setattr(catalog, "MIGRATIONS", catalog.MIGRATIONS[:version])
        con = catalog.connect(path)
    yield con
    con.close()


def test_accounts_that_managed_others_become_admins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    with older(path, 7, monkeypatch) as con:
        for name, role in (("Ada", "edit"), ("Bob", "listen")):
            con.execute(
                "INSERT INTO account (name, key, password, role, created) "
                "VALUES (?, ?, '', ?, 0)",
                [name, name, role],
            )
    con = catalog.connect(path)
    roles = [r["role"] for r in con.execute("SELECT role FROM account ORDER BY name")]
    con.close()
    assert roles == ["admin", "listen"]


def test_icons_of_channels_become_those_of_their_playlists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    with older(path, 9, monkeypatch) as con:
        for id in (1, 2, 3):
            con.execute("INSERT INTO playlist VALUES (?, ?, '', '')", [id, f"List {id}"])
        channels = [
            ("off", 1, 1, b"old", 0),
            ("on", 2, 1, b"new", 1),
            ("plain", 3, 2, None, 1),
        ]
        for id, position, playlist, icon, on_air in channels:
            con.execute(
                "INSERT INTO channel (id, name, position, playlist, icon, icon_stamp, "
                "on_air, open) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                [id, id, position, playlist, icon, icon and icon.decode(), on_air],
            )
    con = catalog.connect(path)
    icons = con.execute("SELECT icon, icon_stamp FROM playlist ORDER BY id").fetchall()
    kept = con.execute("SELECT id, open FROM channel ORDER BY position").fetchall()
    con.close()
    assert [tuple(r) for r in icons] == [(b"new", "new"), (None, None), (None, None)]
    assert [tuple(r) for r in kept] == [("off", 1), ("on", 1), ("plain", 1)]
