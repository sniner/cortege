import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import Library, picture, sign_in
from fastapi.testclient import TestClient
from httpx2 import Response

from cortege import backup, stations
from cortege.accounts import Role
from cortege.backup import Existing, restore, save, to_text
from cortege.covers import icon
from cortege.playlist import END, START, Edge, Node, Playlist
from cortege.segue import Blending
from cortege.service import create_app
from cortege.settings import Settings


@pytest.fixture
def lists(library: Library) -> dict[str, int]:
    """Night contains Evening and has everything a playlist can have."""
    library.add("Band/One", "a", ["A1", "A2", "A3"])
    library.scan()
    con = library.con
    evening = stations.save_playlist(con, "Evening", stations.in_order(["a/1"]))
    graph = Playlist(
        [Node("z", "a/2"), Node("y", "a/3"), Node("x", playlist=evening)],
        [
            Edge(START, "x"),
            Edge("x", "z", 1.0),
            Edge("x", "y", 0.5),
            Edge("y", END),
            Edge("z", END),
        ],
    )
    night = stations.save_playlist(con, "Night", graph)
    stations.set_blend(con, night, Blending.TIGHT)
    stations.set_notes(con, night, "Quiet.\nNo drums.", "")
    stations.set_icon(con, night, icon(picture()))
    return {"Evening": evening, "Night": night}


def stored(library: Library) -> dict[str, tuple[object, ...]]:
    return {
        p.name: (p.id, p.changed, p.graph, p.blend, p.notes, p.icon)
        for p in stations.playlists(library.con)
    }


def saved(library: Library, *ids: int) -> backup.Backup:
    """After it has been a file."""
    return backup.Backup.model_validate_json(to_text(save(library.con, ids)))


def test_file(library: Library, lists: dict[str, int]) -> None:
    text = to_text(save(library.con, [lists["Night"]]))
    evening, night = json.loads(text)["playlists"]
    assert (evening["name"], night["name"]) == ("Evening", "Night")
    assert "notes" not in evening and night["notes"] == "Quiet.\nNo drums."
    # Each track is on a line, in the order of playing.
    first = '{"id": "x", "playlist": "Evening"},'
    second = (
        '{"id": "z", "track": "a/2", "artist": "Band", "title": "A2", "album": "Album"},'
    )
    lines = [line.strip() for line in text.splitlines()]
    assert lines.index(second) == lines.index(first) + 1


def test_nothing_to_do(library: Library, lists: dict[str, int]) -> None:
    file = saved(library, lists["Night"])
    before = stored(library)
    for existing in (None, *Existing):
        done = restore(library.con, file, existing)
        assert (done.new, done.changed, done.same) == ([], [], ["Evening", "Night"])
    assert stored(library) == before


def test_deleted_playlists_come_back(library: Library, lists: dict[str, int]) -> None:
    file = saved(library, lists["Night"])
    for name in ("Night", "Evening"):
        stations.delete_playlist(library.con, lists[name])
    assert restore(library.con, file, None).new == ["Evening", "Night"]
    assert not stored(library)
    done = restore(library.con, file, Existing.REPLACE)
    assert done.new == ["Evening", "Night"]
    [night] = done.outer
    assert stations.playlist(library.con, night).name == "Night"
    assert saved(library, night) == file


def test_older_version_comes_back(library: Library, lists: dict[str, int]) -> None:
    con, night = library.con, lists["Night"]
    file = saved(library, night)
    old = stations.playlist(con, night)
    stations.change_playlist(con, night, "Night", stations.empty(), old.changed)
    stations.set_notes(con, night, "", old.notes)
    stations.set_icon(con, night, None)
    before = stored(library)
    done = restore(con, file, None)
    assert (done.changed, done.same, done.outer) == (["Night"], ["Evening"], [])
    assert stored(library) == before
    assert restore(con, file, Existing.REPLACE).outer == [night]
    assert saved(library, night) == file


def test_import_beside_the_present_version(
    library: Library, lists: dict[str, int]
) -> None:
    """A copy of the inner playlist needs a copy of the outer one."""
    con, evening = library.con, lists["Evening"]
    file = saved(library, lists["Night"])
    base = stations.playlist(con, evening).changed
    now = stations.in_order(["a/3"])
    stations.change_playlist(con, evening, "Evening", now, base)
    before = stored(library)
    done = restore(con, file, Existing.COPY)
    assert (done.new, done.changed) == (["Evening copy", "Night copy"], [])
    after = stored(library)
    assert {name: after[name] for name in before} == before
    [copy] = done.outer
    [inner] = stations.load_playlist(con, copy).contained()
    assert stations.load_playlist(con, inner).nodes["1"].track == "a/1"


def test_tracks_that_are_gone_are_named(library: Library, lists: dict[str, int]) -> None:
    file = saved(library, lists["Evening"])
    library.con.execute("DELETE FROM track WHERE id = '1'")
    library.con.commit()
    assert restore(library.con, file, None).unknown == ["Band: A1 (Album)"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda f: f.update(version=2), "newer cortege"),
        (lambda f: f["playlists"].pop(0), "not in the file"),
        (lambda f: f["playlists"].append(f["playlists"][0]), "same name"),
        (lambda f: f["playlists"][1].update(icon="AAAA"), "picture of Night"),
        (lambda f: f["playlists"][1].update(icon="?"), "picture of Night"),
        (
            lambda f: f["playlists"][0].update(nodes=[{"id": "1", "playlist": "Night"}]),
            "contain each other",
        ),
    ],
)
def test_damaged_file_changes_nothing(
    library: Library, lists: dict[str, int], change, reason: str
) -> None:
    data = json.loads(to_text(save(library.con, [lists["Night"]])))
    data["playlists"][0]["notes"] = "Other"
    change(data)
    before = stored(library)
    with pytest.raises(stations.StationError, match=reason):
        restore(library.con, backup.Backup(**data), Existing.REPLACE)
    assert stored(library) == before


@pytest.fixture
def client(
    library: Library, lists: dict[str, int], tmp_path: Path
) -> Iterator[TestClient]:
    settings = Settings(library.root, library.data, tmp_path / "cache", None, False)
    with TestClient(create_app(settings)) as client:
        sign_in(client, library, "Ada", Role.EDIT)
        yield client


def test_export_and_import(client: TestClient, lists: dict[str, int]) -> None:
    address = f"/api/playlists/{lists['Evening']}"
    old = client.get(address).json()
    client.put(
        address,
        json={k: old[k] for k in ("changed", "nodes", "edges")} | {"name": "Früh/spät"},
    )
    one = client.get("/api/playlists/export", params={"id": lists["Evening"]})
    assert "Fr%C3%BCh_sp%C3%A4t.json" in one.headers["content-disposition"]
    assert [p["name"] for p in one.json()["playlists"]] == ["Früh/spät"]
    assert client.get("/api/playlists/export?id=99").status_code == 404
    everything = client.get("/api/playlists/export")
    assert len(everything.json()["playlists"]) == 2
    assert client.delete(f"/api/playlists/{lists['Night']}").status_code == 204

    def send(data: object, query: str = "") -> Response:
        return client.post(f"/api/playlists/import{query}", json=data)

    assert send(everything.json()).json()["new"] == ["Night"]
    assert len(client.get("/api/playlists").json()) == 1
    done = send(everything.json(), "?existing=replace").json()
    assert (done["new"], done["same"]) == (["Night"], ["Früh/spät"])
    assert len(client.get("/api/playlists").json()) == 2
    assert send({"playlists": "no"}).status_code == 422
