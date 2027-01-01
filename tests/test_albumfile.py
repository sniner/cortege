from pathlib import Path

import pytest

from cortege.albumfile import Album, AlbumFile, AlbumFileError, Track

HAND_WRITTEN = """\
# bought in Hamburg
format = 1
id = "abcd2345"
title = "First"   # sic
artist = ["Somebody"]
date = 1972
genres = [ "Rock" ]
mood = "quiet"

[[tracks]]
id = "1"
file = "01.flac"
title = "One"
# the better take
artist = "Somebody Else"

[[tracks]]
id = "2"
file = "02.flac"
title = "Two"
"""


@pytest.fixture
def path(tmp_path: Path) -> Path:
    file = tmp_path / "album.toml"
    file.write_text(HAND_WRITTEN, encoding="utf-8")
    return file


def test_what_is_written_can_be_read(tmp_path: Path):
    tracks = [
        Track("1-01", "CD 1/01.flac", 'With "quotes"', disc=1, artist=["A", "B"]),
        Track("2-01", "CD 2/01.flac", "Zwei", disc=2, composer=["C"], date="1999-01"),
    ]
    album = Album(
        "q7m2x9kd",
        "Tïtle",
        ["X"],
        date="1984",
        edition_date="2008",
        genres=["Rock", "Pop"],
        tracks=tracks,
    )
    AlbumFile(album).save(tmp_path / "album.toml")
    assert AlbumFile.read(tmp_path / "album.toml").album == album
    assert [p.name for p in tmp_path.iterdir()] == ["album.toml"]


def test_reading_and_saving_changes_nothing(path: Path):
    AlbumFile.read(path).save(path)
    assert path.read_text(encoding="utf-8") == HAND_WRITTEN


def test_a_change_leaves_the_rest_as_it_is(path: Path):
    file = AlbumFile.read(path)
    file.album.date = "1973-05-01"
    file.album.tracks[1].composer = ["A", "B"]
    file.save(path)
    assert path.read_text(encoding="utf-8") == HAND_WRITTEN.replace(
        "date = 1972", 'date = "1973-05-01"'
    ).replace('title = "Two"\n', 'title = "Two"\ncomposer = ["A", "B"]\n')


def test_tracks_can_be_added_and_removed(path: Path):
    file = AlbumFile.read(path)
    del file.album.tracks[0]
    file.album.tracks.append(Track("3", "03.flac", "Three"))
    file.save(path)
    again = AlbumFile.read(path)
    assert [t.title for t in again.album.tracks] == ["Two", "Three"]
    assert "bought in Hamburg" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("format = 1", "format = 2", "newer cortege"),
        ("format = 1", "", "'format = 1' is missing"),
        ('title = "Two"', "", "track 2: 'title' is missing"),
        ('id = "2"', 'id = "1"', "two tracks have the id '1'"),
        ('file = "02.flac"', 'file = "01.flac"', "two tracks have the file"),
        ('genres = [ "Rock" ]', "genres = [1]", "'genres' has to be"),
        ('id = "abcd2345"', 'id = "ab/cd"', "'id' must not contain a slash"),
        ('id = "abcd2345"', "id = ", "not a valid TOML file"),
    ],
)
def test_errors_in_the_file_are_named(path: Path, old: str, new: str, message: str):
    path.write_text(HAND_WRITTEN.replace(old, new), encoding="utf-8")
    with pytest.raises(AlbumFileError, match=message):
        AlbumFile.read(path)
