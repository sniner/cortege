import io
from collections.abc import Iterable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from threnody.tags import Stream, TagError

from cortege import accounts, catalog
from cortege.accounts import Role
from cortege.albumfile import NAME, Album, AlbumFile, Track
from cortege.audio import Audio, Gain
from cortege.scan import Result, scan


def picture(color: str = "red", size: tuple[int, int] = (1000, 500)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


class Library:
    """A library with album.toml files and empty audio files, and its catalog."""

    def __init__(self, folder: Path) -> None:
        self.root = folder / "music"
        self.root.mkdir()
        self.data = folder / "data"
        self.data.mkdir()
        self.con = catalog.connect(self.data / catalog.NAME)
        self.read_files: list[str] = []

    def add(
        self,
        folder: str,
        album_id: str,
        titles: Iterable[str] = ("One", "Two"),
        **values: object,
    ) -> Path:
        path = self.root / folder
        path.mkdir(parents=True, exist_ok=True)
        tracks = [
            Track(id=str(i), file=f"{i:02} {title}.flac", title=title)
            for i, title in enumerate(titles, start=1)
        ]
        fields = {"title": "Album", "artist": ["Band"], "tracks": tracks} | values
        album = Album(id=album_id, **fields)  # pyright: ignore[reportArgumentType]
        for track in album.tracks:
            (path / track.file).touch()
        AlbumFile(album).save(path / NAME)
        return path

    def read(self, path: Path) -> Audio:
        self.read_files.append(path.name)
        if path.read_bytes() == b"broken":
            raise TagError("no audio")
        return Audio(
            Stream("flac", 100.0, 900_000, 44100, 2, 16), Gain(-5.0, 0.9, -4.0, 1.0)
        )

    def scan(self, *, allow_missing: bool = False) -> Result:
        self.read_files.clear()
        return scan(self.con, self.root, read=self.read, allow_missing=allow_missing)

    def titles(self, sort: str = "artist", **wanted: object) -> list[str]:
        chosen = catalog.Filter(**wanted)  # pyright: ignore[reportArgumentType]
        return [r["title"] for r in catalog.albums(self.con, chosen, sort, 0, 100)[1]]


PASSWORD = "correct horse"


def sign_in(client: TestClient, library: Library, name: str, role: Role) -> None:
    accounts.add(library.con, name, PASSWORD, role)
    login = {"name": name, "password": PASSWORD}
    assert client.post("/api/login", json=login).status_code == 200


@pytest.fixture(autouse=True)
def cheap_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts, "COST", 2)


@pytest.fixture
def library(tmp_path: Path):
    made = Library(tmp_path)
    yield made
    made.con.close()
