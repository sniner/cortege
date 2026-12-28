import io
import time
from collections.abc import Iterator
from datetime import datetime
from datetime import time as clock
from pathlib import Path

import pytest
from conftest import Library, picture, sign_in
from fastapi.testclient import TestClient
from PIL import Image

from cortege.accounts import Role
from cortege.service import Settings, create_app, seconds_until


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
