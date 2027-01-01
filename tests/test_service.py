import io
import json
import re
import time
from collections.abc import Iterator
from datetime import datetime
from datetime import time as clock
from pathlib import Path

import pytest
from conftest import Library, picture, sign_in
from fastapi.testclient import TestClient
from PIL import Image

from cortege import catalog
from cortege.accounts import Role
from cortege.levels import Levels, Silence, store
from cortege.scanner import seconds_until
from cortege.service import create_app
from cortege.settings import Settings


@pytest.fixture
def client(library: Library, tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(library.root, library.data, tmp_path / "cache", None, False)
    with TestClient(create_app(settings)) as client:
        sign_in(client, library, "Ada", Role.EDIT)
        yield client


def test_albums_and_album(library: Library, client: TestClient) -> None:
    library.add("Band/Album", "a", date="1984")
    library.scan()
    page = client.get("/api/albums", params={"q": "alb", "from": 1984}).json()
    assert page["total"] == 1
    assert page["items"][0] == {
        "id": "a", "title": "Album", "artist": ["Band"], "year": 1984, "cover": None
    }  # fmt: skip
    album = client.get("/api/albums/a").json()
    assert album["duration"] == 200
    assert [t["title"] for t in album["tracks"]] == ["One", "Two"]
    assert client.get("/api/albums/x").status_code == 404
    assert client.get("/api/tracks", params={"q": "two"}).json()["total"] == 1
    page = client.get("/api/tracks", params={"from": 1984, "offset": 1}).json()
    assert (page["total"], [t["title"] for t in page["items"]]) == (2, ["Two"])
    assert (page["items"][0]["year"], page["items"][0]["position"]) == (1984, 2)
    assert [t["position"] for t in album["tracks"]] == [1, 2]
    assert {t["track_gain"] for t in [*album["tracks"], *page["items"]]} == {-5.0}
    assert client.get("/api/tracks", params={"limit": 0}).json() == {
        "total": 2, "items": []
    }  # fmt: skip
    assert client.get("/api/library").json()["tracks"] == 2


def test_cover(library: Library, client: TestClient) -> None:
    folder = library.add("Band/Album", "a", cover="cover.png")
    (folder / "cover.png").write_bytes(picture())
    library.scan()
    address = client.get("/api/albums/a").json()["cover"]
    response = client.get(address, params={"size": 96})
    assert response.headers["content-type"] == "image/jpeg"
    assert "immutable" in response.headers["cache-control"]
    assert Image.open(io.BytesIO(response.content)).size == (96, 48)
    assert client.get(address, params={"size": 97}).status_code == 400
    assert client.get("/api/covers/a/1-1").status_code == 404


def test_cover_outside_the_library(library: Library, client: TestClient) -> None:
    (library.root.parent / "secret.png").write_bytes(picture())
    library.add("Band/Album", "a", cover="../../../secret.png")
    library.scan()
    address = client.get("/api/albums/a").json()["cover"]
    assert client.get(address).status_code == 404


def test_scan_on_request(library: Library, client: TestClient) -> None:
    library.add("Band/Album", "a")
    assert client.post("/api/library/scan").status_code == 202
    state = client.get("/api/library").json()
    for _ in range(100):
        if state["scan"]["finished"]:
            break
        time.sleep(0.05)
        state = client.get("/api/library").json()
    assert state["albums"] == 1
    # The files are empty, so the real reader cannot make sense of them.
    assert state["scan"]["problem_count"] == 2


def test_update_on_request(
    library: Library, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(client, library, "Eve", Role.ADMIN)
    (library.root / "Band/New").mkdir(parents=True)
    (library.root / "Band/New/01 Song.flac").touch()
    with monkeypatch.context() as patch:
        patch.setattr(client.app.state.scanner, "read_only", "it is mounted")  # pyright: ignore
        assert client.get("/api/library").json()["read_only"] == "it is mounted"
        answer = client.post("/api/library/update")
        assert answer.status_code == 409 and "it is mounted" in answer.json()["detail"]
    assert client.get("/api/library").json()["read_only"] is None
    assert client.post("/api/library/update").status_code == 202
    state = client.get("/api/library").json()
    for _ in range(100):
        if not state["scan"]["running"]:
            break
        time.sleep(0.05)
        state = client.get("/api/library").json()
    assert state["scan"]["updated"] == {"new": 1, "changed": 0}
    assert state["albums"] == 1


def test_silence_in_a_track(library: Library, client: TestClient) -> None:
    library.add("Band/Album", "a")
    library.scan()
    row = catalog.tracks(library.con, "a")[0]
    store(library.con, row, Levels(100.0, -12.0, 0.0, 99.0, silence=Silence(40.0, 7.0)))
    album = client.get("/api/albums/a").json()
    found = client.get("/api/tracks").json()["items"]
    for tracks in (album["tracks"], found):
        assert [t["silence"] for t in tracks] == [{"start": 40, "length": 7}, None]


def test_pages(client: TestClient) -> None:
    assert "<title>cortege</title>" in client.get("/").text
    assert "<title>cortege studio</title>" in client.get("/studio").text
    assert client.get("/icon.svg").headers["content-type"].startswith("image/svg+xml")


def test_seconds_until() -> None:
    now = datetime(2026, 1, 1, 3, 0)
    assert seconds_until(clock(4, 0), now) == 3600
    assert seconds_until(clock(3, 0), now) == 24 * 3600


def test_status(client: TestClient) -> None:
    status = client.get("/api/status").json()
    assert status["version"] and status["started"] <= status["time"]


def test_what_an_installed_player_needs(client: TestClient) -> None:
    manifest = client.get("/manifest.webmanifest")
    assert manifest.headers["content-type"] == "application/manifest+json"
    for icon in manifest.json()["icons"]:
        answer = client.get(f"/{icon['src']}")
        assert answer.headers["content-type"] == "image/png"
        width, height = Image.open(io.BytesIO(answer.content)).size
        assert icon["sizes"] == f"{width}x{height}"
    worker = client.get("/sw.js")
    assert "javascript" in worker.headers["content-type"]
    assert worker.headers["cache-control"] == "no-cache"
    kept = re.search(r"const PAGE = (.+);\nconst KEPT = \[PAGE, (.+)\];", worker.text)
    assert kept
    for path in json.loads(f"[{kept[1]}, {kept[2]}]"):
        assert client.get(path).status_code == 200, path
