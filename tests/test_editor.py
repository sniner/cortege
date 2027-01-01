import io
import time
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

import pytest
from conftest import Library, picture, sign_in
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image

from cortege import stations
from cortege.accounts import Role
from cortege.playlist import END, START, Edge, Node, Playlist
from cortege.service import create_app
from cortege.settings import Settings


@pytest.fixture
def client(library: Library, tmp_path: Path) -> Iterator[TestClient]:
    library.add("Band/One", "a", ["A1", "A2"])
    library.scan()
    settings = Settings(library.root, library.data, tmp_path / "cache", None, False)
    with TestClient(create_app(settings)) as client:
        sign_in(client, library, "Ada", Role.EDIT)
        yield client


def branched(changed: str, **values: object) -> dict[str, object]:
    """Either track, the first three times as often."""
    return {
        "name": "Evening",
        "changed": changed,
        "nodes": [{"id": "x", "track": "a/1"}, {"id": "y", "track": "a/2"}],
        "edges": [
            {"source": "start", "target": "x", "weight": 1},
            {"source": "start", "target": "y", "weight": 0.5},
            {"source": "x", "target": "end"},
            {"source": "y", "target": "end"},
        ],
    } | values


def test_playlist_from_empty_to_deleted(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": " Evening "}).json()
    assert (new["name"], new["nodes"]) == ("Evening", [])
    assert client.post("/api/playlists", json={"name": "Evening"}).status_code == 409
    assert client.post("/api/playlists", json={"name": "  "}).status_code == 422

    address = f"/api/playlists/{new['id']}"
    saved = client.put(address, json=branched(new["changed"])).json()
    assert saved["tracks"]["a/2"]["title"] == "A2"
    assert not saved["tracks"]["a/2"]["missing"]
    assert client.get(address).json() == saved
    [item] = client.get("/api/playlists").json()
    assert (item["tracks"], item["duration"]) == (2, pytest.approx(100))

    assert client.delete(address).status_code == 204
    assert client.get(address).status_code == 404


def test_older_version_does_not_replace_a_newer_one(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Evening"}).json()
    address = f"/api/playlists/{new['id']}"
    client.put(address, json=branched(new["changed"]))
    response = client.put(address, json=branched(new["changed"], name="Mine"))
    assert response.status_code == 409
    assert "elsewhere" in response.json()["detail"]


def test_circle_is_refused(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Evening"}).json()
    edges = [
        {"source": "start", "target": "x"},
        {"source": "x", "target": "y"},
        {"source": "y", "target": "x"},
        {"source": "y", "target": "end"},
    ]
    body = branched(new["changed"], edges=edges)
    response = client.put(f"/api/playlists/{new['id']}", json=body)
    assert response.status_code == 422
    assert "circle" in response.json()["detail"]


@pytest.mark.parametrize("weight", [0, 1.5, 1e308])
def test_weight_out_of_range_is_refused(client: TestClient, weight: float) -> None:
    new = client.post("/api/playlists", json={"name": "Evening"}).json()
    edges = [
        {"source": "start", "target": "x", "weight": weight},
        {"source": "x", "target": "y"},
        {"source": "y", "target": "end"},
    ]
    body = branched(new["changed"], edges=edges)
    response = client.put(f"/api/playlists/{new['id']}", json=body)
    assert response.status_code == 422


def test_stored_weight_above_the_limit_can_be_read(
    library: Library, client: TestClient
) -> None:
    edges = [Edge(START, "1", 5.0), Edge("1", END)]
    playlist = Playlist([Node("1", "a/1")], edges)
    id = stations.save_playlist(library.con, "Old", playlist)
    found = client.get(f"/api/playlists/{id}").json()
    assert [e["weight"] for e in found["edges"]] == [5, 1]


def test_on_air(client: TestClient) -> None:
    playlist = client.post("/api/playlists", json={"name": "Late Night"}).json()
    address = f"/api/playlists/{playlist['id']}"
    assert not client.get("/api/playlists").json()[0]["on_air"]
    assert client.put(f"{address}/on-air", json={"on": True}).status_code == 204
    # The radio has taken over the change when the request returns.
    [channel] = client.get("/api/channels").json()
    assert (channel["id"], channel["name"]) == ("late-night", "Late Night")
    assert client.get("/api/playlists").json()[0]["on_air"]

    response = client.delete(address)
    assert response.status_code == 409
    assert response.json()["detail"] == "the playlist is on air, switch that off first"
    client.put(address, json=branched(playlist["changed"], name="Night"))
    assert client.get("/api/channels").json()[0]["name"] == "Night"

    client.put(f"{address}/on-air", json={"on": False})
    assert client.get("/api/channels").json() == []
    # The address is the same the next time.
    client.put(f"{address}/on-air", json={"on": True})
    [channel] = client.get("/api/channels").json()
    assert channel["id"] == "late-night"
    client.put(f"{address}/on-air", json={"on": False})
    assert client.delete(address).status_code == 204
    assert client.put(f"{address}/on-air", json={"on": True}).status_code == 404


def test_addresses_of_channels_differ(client: TestClient) -> None:
    for name in ["Früh", "Fruh", "!!"]:
        id = client.post("/api/playlists", json={"name": name}).json()["id"]
        client.put(f"/api/playlists/{id}/on-air", json={"on": True})
    channels = {c["name"]: c["id"] for c in client.get("/api/channels").json()}
    assert channels == {"Früh": "fruh", "Fruh": "fruh-2", "!!": f"playlist-{id}"}


def test_picture_of_a_playlist(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Night"}).json()
    playlist = f"/api/playlists/{new['id']}"
    assert new["icon"] is None
    address = f"{playlist}/icon"
    icon = client.put(address, content=picture()).json()["icon"]
    with Image.open(io.BytesIO(client.get(icon).content)) as image:
        assert (image.format, image.size) == ("PNG", (512, 512))
    assert client.put(address, content=b"text").status_code == 422
    assert client.put(address, content=bytes(10_000_001)).status_code == 413
    assert client.put("/api/playlists/99/icon", content=picture()).status_code == 404
    assert client.delete("/api/playlists/99/icon").status_code == 404

    # It is there wherever the playlist is, but a copy has to look different.
    client.put(f"{playlist}/on-air", json={"on": True})
    assert client.get("/api/channels").json()[0]["icon"] == icon
    assert client.get("/api/playlists").json()[0]["icon"] == icon
    assert client.post(f"{playlist}/copy").json()["icon"] is None
    # Saving an older version still works, the picture is not a part of it.
    assert client.put(playlist, json=branched(new["changed"])).json()["icon"] == icon

    assert client.delete(address).status_code == 204
    assert client.get("/api/channels").json()[0]["icon"] is None
    assert client.get(icon).status_code == 404


def test_blending_of_a_playlist(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Night"}).json()
    playlist = f"/api/playlists/{new['id']}"
    assert new["blend"] == "normal"
    assert client.put(f"{playlist}/blend", json={"blend": "tight"}).status_code == 204
    assert client.put(f"{playlist}/blend", json={"blend": "hard"}).status_code == 422
    missing = client.put("/api/playlists/99/blend", json={"blend": "off"})
    assert missing.status_code == 404
    assert client.post(f"{playlist}/copy").json()["blend"] == "tight"
    # Saving an older version still works, this is not a part of it.
    saved = client.put(playlist, json=branched(new["changed"])).json()
    assert saved["blend"] == "tight"


def test_notes_on_a_playlist(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Night"}).json()
    playlist = f"/api/playlists/{new['id']}"
    assert new["notes"] == ""

    def write(notes: str, before: str) -> Response:
        return client.put(f"{playlist}/notes", json={"notes": notes, "before": before})

    text = "Quiet voices.\n\nNo drums."
    assert write(f"  {text}\n", "").json()["notes"] == text
    assert [p["notes"] for p in client.get("/api/playlists").json()] == [text]
    # Somebody who has not seen this text does not replace it.
    assert write("Loud ones.", "").status_code == 409
    assert write("x" * 5001, text).status_code == 422
    assert client.get(playlist).json()["notes"] == text
    assert client.post(f"{playlist}/copy").json()["notes"] == text
    # They are not a part of the version that is saved with the tracks.
    saved = client.put(playlist, json=branched(new["changed"])).json()
    assert saved["notes"] == text
    assert write("", text).json()["notes"] == ""
    body = {"notes": "", "before": ""}
    assert client.put("/api/playlists/99/notes", json=body).status_code == 404


def test_notes_are_stored_in_one_form(client: TestClient) -> None:
    """A Mac may send an umlaut as two characters."""
    new = client.post("/api/playlists", json={"name": "Night"}).json()
    address = f"/api/playlists/{new['id']}/notes"
    one, two = "Bj\u00f6rk", "Bjo\u0308rk"
    assert client.put(address, json={"notes": two, "before": ""}).json()["notes"] == one
    assert client.put(address, json={"notes": "", "before": two}).status_code == 200


def test_names_are_stored_in_one_form(library: Library, client: TestClient) -> None:
    one, two = "Bj\u00f6rk", "Bjo\u0308rk"
    first = client.post("/api/playlists", json={"name": two}).json()
    assert first["name"] == one
    assert client.post("/api/playlists", json={"name": one}).status_code == 409
    other = client.post("/api/playlists", json={"name": "Night"}).json()
    address = f"/api/playlists/{other['id']}"
    body = branched(other["changed"], name=two)
    assert client.put(address, json=body).status_code == 409

    # As an older version has stored it.
    library.con.execute("UPDATE playlist SET name = ? WHERE id = ?", [two, first["id"]])
    library.con.commit()
    assert client.post("/api/playlists", json={"name": two}).status_code == 409
    assert client.put(address, json=body).status_code == 409
    own = f"/api/playlists/{first['id']}"
    saved = client.put(own, json=branched(first["changed"], name=two))
    assert saved.json()["name"] == one


def test_covers_of_a_playlist(library: Library, client: TestClient) -> None:
    for n in range(5):
        folder = library.add(f"Band/{n}", f"c{n}", ["Song"], cover="cover.png")
        (folder / "cover.png").write_bytes(picture())
    library.scan()
    # The first one has no cover, and the second one is in it twice.
    tracks = ["a/1", "c0/1", "c0/1", "c1/1", "c2/1", "c3/1", "c4/1"]
    id = stations.save_playlist(library.con, "Night", stations.in_order(tracks))
    covers = client.get(f"/api/playlists/{id}").json()["covers"]
    assert [c.split("/")[3] for c in covers] == ["c0", "c1", "c2", "c3"]
    client.put(f"/api/playlists/{id}/on-air", json={"on": True})
    assert client.get("/api/channels").json()[0]["covers"] == covers
    assert client.get("/api/playlists").json()[0]["covers"] == covers


def test_channels_are_sorted_by_name(client: TestClient) -> None:
    for name in ["Mix 10", "Zoo", "night", "Übermut", "Evening", "Mix 2", "Ärger"]:
        id = client.post("/api/playlists", json={"name": name}).json()["id"]
        client.put(f"/api/playlists/{id}/on-air", json={"on": True})
    names = [c["name"] for c in client.get("/api/channels").json()]
    assert names == ["Ärger", "Evening", "Mix 2", "Mix 10", "night", "Übermut", "Zoo"]
    assert [p["name"] for p in client.get("/api/playlists").json()] == names


def test_audience(library: Library, client: TestClient) -> None:
    playlist = client.post("/api/playlists", json={"name": "Night"}).json()["id"]
    client.put(f"/api/playlists/{playlist}/on-air", json={"on": True})
    now = time.time()
    rows = [("night", now - 3 * 3600, 2), ("night", now - 1800, 5), ("day", now - 60, 9)]
    library.con.executemany("INSERT INTO audience VALUES (?, ?, ?)", rows)
    found = client.get("/api/channels/night/audience?hours=1").json()["changes"]
    assert [c["listeners"] for c in found] == [2, 5]
    assert found[0]["time"] == pytest.approx(now - 3600, abs=5)


def test_plays_of_a_track(library: Library, client: TestClient) -> None:
    library.add("Band/Two", "b")
    library.scan()
    playlist = stations.save_playlist(library.con, "P", stations.empty())
    stations.add_channel(library.con, "Night", playlist)
    rows = [("night", 100.0, 0), ("gone", 50.0, 0), ("night", 200.0, 1)]
    library.con.executemany(
        "INSERT INTO play (channel, node, album, track, start, duration, gain, failed) "
        "VALUES (?, 'n', 'b', '2', ?, 1, 0, ?)",
        rows,
    )
    first, second = client.get("/api/albums/b").json()["tracks"]
    assert (first["plays"], first["played"]) == (0, None)
    assert (second["plays"], second["played"], second["played_on"]) == (2, 100, "Night")
    albums = client.get("/api/albums?sort=-plays").json()["items"]
    assert [a["id"] for a in albums] == ["b", "a"]


def test_playlist_in_a_playlist(client: TestClient) -> None:
    def save(playlist: dict[str, object], node: dict[str, object]) -> Response:
        edges = [{"source": "start", "target": "n"}, {"source": "n", "target": "end"}]
        body = {**playlist, "nodes": [{"id": "n", **node}], "edges": edges}
        return client.put(f"/api/playlists/{playlist['id']}", json=body)

    new = client.post("/api/playlists", json={"name": "Part"}).json()
    part = client.put(f"/api/playlists/{new['id']}", json=branched(new["changed"])).json()
    outer = client.post("/api/playlists", json={"name": "Outer"}).json()
    saved = save(outer, {"playlist": part["id"]}).json()
    [inner] = saved["playlists"]
    assert (inner["name"], inner["tracks"], inner["duration"]) == ("Evening", 2, 100)
    assert client.get(f"/api/playlists/{part['id']}").json()["part_of"] == ["Outer"]

    # Neither a circle nor a node without anything to play is stored.
    response = save(part, {"playlist": outer["id"]})
    assert response.status_code == 422
    assert "Outer cannot be part" in response.json()["detail"]
    assert save(saved, {}).status_code == 422
    assert save(saved, {"playlist": 99}).status_code == 404

    client.put(f"/api/playlists/{outer['id']}/on-air", json={"on": True})
    [channel] = client.get("/api/channels").json()
    assert channel["parts"] == [part["id"], outer["id"]]
    assert [p["node"] for p in channel["now"]["places"]][0] == "n"
    response = client.delete(f"/api/playlists/{part['id']}")
    assert response.status_code == 409
    assert response.json()["detail"] == "the playlist is part of Outer"


def test_parts_are_listed_in_the_order_they_are_played(client: TestClient) -> None:
    def filled(name: str, *nodes: dict[str, object]) -> int:
        new = client.post("/api/playlists", json={"name": name}).json()
        ids = ["start", *(str(n["id"]) for n in nodes), "end"]
        edges = [{"source": s, "target": t} for s, t in pairwise(ids)]
        # The order in which the nodes are stored must not matter.
        body = {**new, "nodes": nodes[::-1], "edges": edges}
        assert client.put(f"/api/playlists/{new['id']}", json=body).status_code == 200
        return new["id"]

    deep = filled("Deep", {"id": "x", "track": "a/1"})
    first = filled("First", {"id": "x", "playlist": deep})
    second = filled("Second", {"id": "x", "track": "a/2"})
    outer = filled(
        "Outer",
        {"id": "a", "playlist": second},
        {"id": "b", "track": "a/1"},
        {"id": "c", "playlist": first},
        {"id": "d", "playlist": second},
    )
    contains = {p["id"]: p["contains"] for p in client.get("/api/playlists").json()}
    assert contains == {deep: [], first: [deep], second: [], outer: [second, first]}


def test_copy_of_a_playlist(client: TestClient) -> None:
    new = client.post("/api/playlists", json={"name": "Evening"}).json()
    address = f"/api/playlists/{new['id']}"
    original = client.put(address, json=branched(new["changed"])).json()
    client.put(f"{address}/on-air", json={"on": True})

    response = client.post(f"{address}/copy")
    assert response.status_code == 201
    copy = response.json()
    assert copy["name"] == "Evening copy"
    assert (copy["nodes"], copy["edges"]) == (original["nodes"], original["edges"])
    on_air = {p["name"]: p["on_air"] for p in client.get("/api/playlists").json()}
    assert on_air == {"Evening": True, "Evening copy": False}

    again = client.post(f"/api/playlists/{copy['id']}/copy").json()
    assert again["name"] == "Evening copy 2"
    assert client.post("/api/playlists/999/copy").status_code == 404


def test_copy_of_a_playlist_with_parts_and_a_long_name(client: TestClient) -> None:
    part = client.post("/api/playlists", json={"name": "Part"}).json()
    new = client.post("/api/playlists", json={"name": "x" * 80}).json()
    nodes = [{"id": "x", "playlist": part["id"]}, {"id": "y", "track": "a/2"}]
    body = branched(new["changed"], name=new["name"], nodes=nodes)
    client.put(f"/api/playlists/{new['id']}", json=body)

    copy = client.post(f"/api/playlists/{new['id']}/copy").json()
    assert copy["name"] == "x" * 75 + " copy"
    assert [p["id"] for p in copy["playlists"]] == [part["id"]]
    # The part knows the copy, so it cannot be deleted.
    assert client.delete(f"/api/playlists/{new['id']}").status_code == 204
    assert client.delete(f"/api/playlists/{part['id']}").status_code == 409


def test_playlists_of_a_track(client: TestClient) -> None:
    def add(name: str, *tracks: str) -> int:
        new = client.post("/api/playlists", json={"name": name}).json()
        stops = ["start", *(f"n{i}" for i in range(len(tracks))), "end"]
        body = {
            "name": name,
            "changed": new["changed"],
            "nodes": [
                {"id": node, "track": track}
                for node, track in zip(stops[1:-1], tracks, strict=True)
            ],
            "edges": [
                {"source": a, "target": b} for a, b in zip(stops, stops[1:], strict=False)
            ],
        }
        client.put(f"/api/playlists/{new['id']}", json=body)
        return new["id"]

    second = add("Part 10", "a/1")
    first = add("Part 2", "a/1", "a/2", "a/1")
    expected = [
        [
            {"playlist": first, "name": "Part 2", "times": 2},
            {"playlist": second, "name": "Part 10", "times": 1},
        ],
        [{"playlist": first, "name": "Part 2", "times": 1}],
    ]
    tracks = client.get("/api/albums/a").json()["tracks"]
    assert [t["playlists"] for t in tracks] == expected
    found = client.get("/api/tracks", params={"q": "a1"}).json()["items"]
    assert [t["playlists"] for t in found] == expected[:1]
    client.delete(f"/api/playlists/{first}")
    client.delete(f"/api/playlists/{second}")
    tracks = client.get("/api/albums/a").json()["tracks"]
    assert [t["playlists"] for t in tracks] == [[], []]


def test_playlists_are_sorted_by_number(client: TestClient) -> None:
    for name in ["part 10", "Part 2", "Alone", "Part"]:
        client.post("/api/playlists", json={"name": name})
    names = [p["name"] for p in client.get("/api/playlists").json()]
    assert names == ["Alone", "Part", "Part 2", "part 10"]
