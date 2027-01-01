import contextlib
import shutil
import sqlite3
import threading
from pathlib import Path

import pytest
from conftest import Library, picture

from cortege import catalog
from cortege.albumfile import NAME
from cortege.audio import Audio
from cortege.scan import ScanRefused


def problems(library: Library) -> list[str]:
    return [what for _, what in library.scan().problems]


def test_first_scan_and_unchanged_library(library: Library) -> None:
    library.add("Band/Album (1984)", "a", date="1984-02-14")
    result = library.scan()
    assert (result.albums, result.new, result.read) == (1, 1, 2)
    row = catalog.album(library.con, "a")
    assert row and (row["year"], row["folder"]) == (1984, "Band/Album (1984)")
    assert [t["duration"] for t in catalog.tracks(library.con, "a")] == [100, 100]

    result = library.scan()
    assert (result.new, result.changed, result.gone, result.read) == (0, 0, 0, 0)
    assert not library.read_files


def test_renamed_folder_keeps_album(library: Library) -> None:
    folder = library.add("Band/Album (1983)", "a")
    library.scan()
    folder.rename(folder.with_name("Album (1984)"))
    result = library.scan()
    assert (result.new, result.changed, result.gone, result.read) == (0, 1, 0, 0)
    row = catalog.album(library.con, "a")
    assert row and row["folder"] == "Band/Album (1984)" and not row["gone"]


def test_removed_album_is_marked_and_comes_back(library: Library) -> None:
    folder = library.add("Band/Album", "a")
    library.add("Band/Other", "b", title="Other")
    library.scan()
    away = library.root.parent / "away"
    shutil.move(folder, away)
    assert library.scan().gone == 1
    assert library.titles() == ["Other"]
    assert catalog.album(library.con, "a") is not None
    assert catalog.totals(library.con).albums == 1
    shutil.move(away, folder)
    library.scan()
    assert library.titles() == ["Album", "Other"]


def test_refuses_when_much_is_gone(library: Library) -> None:
    for i in range(6):
        library.add(f"Band/Album {i}", f"a{i}", title=f"Album {i}")
    library.scan()
    for i in range(5):
        shutil.rmtree(library.root / f"Band/Album {i}")
    with pytest.raises(ScanRefused, match="5 of 6 albums"):
        library.scan()
    assert len(library.titles()) == 6
    assert library.scan(allow_missing=True).gone == 5


def test_missing_file(library: Library) -> None:
    folder = library.add("Band/Album", "a")
    library.scan()
    (folder / "01 One.flac").unlink()
    [problem] = problems(library)
    assert problem.startswith("01 One.flac is listed")
    assert [t["missing"] for t in catalog.tracks(library.con, "a")] == [1, 0]
    (folder / "01 One.flac").touch()
    assert not problems(library)
    assert [t["missing"] for t in catalog.tracks(library.con, "a")] == [0, 0]


def test_broken_album_file_leaves_the_album_as_it_was(library: Library) -> None:
    folder = library.add("Band/Album", "a")
    library.scan()
    (folder / NAME).write_text("format = ")
    [problem] = problems(library)
    assert "not a valid TOML file" in problem
    assert library.titles() == ["Album"]


def test_copied_album(library: Library) -> None:
    folder = library.add("Band/Album", "a")
    shutil.copytree(folder, folder.with_name("Copy"))
    [problem] = problems(library)
    assert "same id as the one in Band/Album" in problem
    assert library.scan().albums == 1


def test_folders_without_album_file(library: Library) -> None:
    library.add("Band/Album", "a")
    (library.root / "Band/Album/CD 2").mkdir()
    (library.root / "Band/Album/CD 2/x.flac").touch()
    (library.root / "Band/New").mkdir()
    (library.root / "Band/New/x.flac").touch()
    assert library.scan().undescribed == ["Band/New"]


def test_unreadable_audio_file_is_reported_every_time(library: Library) -> None:
    folder = library.add("Band/Album", "a")
    (folder / "02 Two.flac").write_bytes(b"broken")
    assert problems(library) == ["cannot be read: no audio"]
    assert problems(library) == ["cannot be read: no audio"]
    assert library.read_files == ["02 Two.flac"]


def test_changed_album_file_keeps_what_was_read(library: Library) -> None:
    library.add("Band/Album", "a")
    library.scan()
    library.add("Band/Album", "a", title="Another name", titles=["One", "Two", "Three"])
    result = library.scan()
    # touch() changed the time of the files, so they are read again.
    assert result.changed == 1
    assert library.titles() == ["Another name"]
    assert len(catalog.tracks(library.con, "a")) == 3


def test_cover_stamp_changes_with_the_file(library: Library) -> None:
    folder = library.add("Band/Album", "a", cover="cover.png")
    assert problems(library) == ["cover.png: No such file or directory"]
    (folder / "cover.png").write_bytes(picture())
    library.scan()
    first = catalog.album(library.con, "a")
    (folder / "cover.png").write_bytes(picture(size=(400, 400)))
    library.scan()
    second = catalog.album(library.con, "a")
    assert first and second and first["cover_stamp"] != second["cover_stamp"]


def test_cover_in_an_audio_file(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked: list[str] = []

    def has_embedded(path: Path) -> bool:
        looked.append(path.name)
        return path.read_bytes() == b"picture"

    def stamps() -> list[str]:
        looked.clear()
        library.scan()
        rows = library.con.execute("SELECT cover_stamp FROM album ORDER BY id")
        return [row["cover_stamp"] for row in rows]

    monkeypatch.setattr("cortege.scan.has_embedded", has_embedded)
    with_picture = library.add("Band/A", "a", ["A1", "A2"])
    without = library.add("Band/B", "b", ["B1"])
    (with_picture / "01 A1.flac").write_bytes(b"picture")
    first = stamps()
    assert looked == ["01 A1.flac", "01 B1.flac"]
    assert [s.startswith("-") for s in first] == [False, True]
    # Files that are the same are not opened again.
    assert stamps() == first
    assert looked == []
    (without / "01 B1.flac").write_bytes(b"picture")
    second = stamps()
    assert looked == ["01 B1.flac"]
    assert second[0] == first[0] and not second[1].startswith("-")


def test_others_can_write_while_files_are_read(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = library.read
    done: list[str] = []
    one_at_a_time = threading.Lock()  # or the readers would lock each other out

    def write(what: str) -> None:
        database = library.data / catalog.NAME
        with (
            one_at_a_time,
            contextlib.closing(sqlite3.connect(database, timeout=0)) as con,
        ):
            con.execute("UPDATE album SET added = added")
            con.commit()
        done.append(what)

    def has_embedded(_: Path) -> bool:
        write("cover")
        return True

    def slow_read(path: Path) -> Audio:
        write("audio")
        return read(path)

    monkeypatch.setattr("cortege.scan.has_embedded", has_embedded)
    monkeypatch.setattr("cortege.scan.COVERS", 1)
    monkeypatch.setattr(library, "read", slow_read)
    library.add("Band/A", "a", ["A1"])
    library.add("Band/B", "b", ["B1"])
    library.scan()
    assert sorted(done) == ["audio", "audio", "cover", "cover"]
