import sqlite3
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


def found(library: Library, query: str) -> list[str]:
    return [r["title"] for r in catalog.find_tracks(library.con, query, 10)[1]]


def test_order(filled: Library) -> None:
    assert filled.titles() == ["Back in Black", "Stage Fright", "Debut", "Mixed"]
    assert filled.titles("year")[0] == "Stage Fright"
    assert filled.titles("-year") == ["Debut", "Back in Black", "Stage Fright", "Mixed"]


@pytest.mark.parametrize("query", ["bjork", "BJÖRK deb", "debut"])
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
    assert ("Hard Rock", 1) in catalog.genres(filled.con)
    assert catalog.decades(filled.con) == [(1970, 1), (1980, 1), (1990, 1)]


def test_find_tracks(filled: Library) -> None:
    assert found(filled, "shape i'm") == ["The Shape I'm In"]
    assert found(filled, "ac/dc bells") == ["Hells Bells"]
    assert found(filled, "guest song") == ["Song"]
    assert found(filled, "") == []


def test_other_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA user_version = 99")
    con.close()
    with pytest.raises(catalog.CatalogError, match="version 99"):
        catalog.connect(path)


def test_accounts_that_managed_others_become_admins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    with monkeypatch.context() as before:
        before.setattr(catalog, "VERSION", 7)
        before.setattr(catalog, "MIGRATIONS", catalog.MIGRATIONS[:7])
        con = catalog.connect(path)
        for name, role in (("Ada", "edit"), ("Bob", "listen")):
            con.execute(
                "INSERT INTO account (name, key, password, role, created) "
                "VALUES (?, ?, '', ?, 0)",
                [name, name, role],
            )
        con.close()
    con = catalog.connect(path)
    roles = [r["role"] for r in con.execute("SELECT role FROM account ORDER BY name")]
    con.close()
    assert roles == ["admin", "listen"]
