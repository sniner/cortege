import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest
from threnody import AudioFile, Stream, TagError, Tags, resolve_only

from cortege.albumfile import NAME, AlbumFile
from cortege.cli import main
from cortege.describe import Change, describe, why_read_only

STREAM = Stream("flac", 180.0, 900_000, 44100, 2, 16)


class Library:
    """A library of empty files whose tags are kept here."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.tags: dict[Path, Tags] = {}
        self.read_files: list[str] = []

    def add(self, path: str, title: str | None = None, **tags: object) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
        credits = [("artist", tags.pop("artist", "Band"))]
        if album_artist := tags.pop("album_artist", "Band"):
            credits.append(("album_artist", album_artist))
        values = {"album": "Album", "credits": credits, "genres": ["Rock"]} | tags
        self.tags[file] = Tags(title=title, **values)  # pyright: ignore[reportArgumentType]

    def read(self, path: Path) -> AudioFile:
        self.read_files.append(path.name)
        if path not in self.tags:
            raise TagError("broken")
        return AudioFile(STREAM, self.tags[path])

    def describe(self, *only: str) -> dict[str, Change]:
        """Describe the library and write the files."""
        self.read_files.clear()
        changes = describe(self.root, only=frozenset(map(Path, only)), read=self.read)
        for c in changes:
            if c.writes and c.file:
                c.file.save(self.root / c.folder / NAME)
        return {c.folder.as_posix(): c for c in changes}


@pytest.fixture
def library(tmp_path: Path) -> Library:
    lib = Library(tmp_path)
    lib.add("Band/First/01 - One.flac", "One", number=1, date="1972")
    lib.add("Band/First/02 - Two.flac", "Two", number=2, date="1972", artist="Guest")
    (tmp_path / "Band/First/Folder.jpg").touch()
    return lib


def ids(change: Change) -> list[tuple[str, str]]:
    assert change.file
    return [(t.id, t.file) for t in change.file.album.tracks]


def test_an_album_is_described_from_its_tags(library: Library):
    library.describe()
    album = AlbumFile.read(library.root / "Band/First" / NAME).album
    assert (album.title, album.artist, album.date) == ("Album", ["Band"], "1972")
    assert (album.genres, album.cover) == (["Rock"], "Folder.jpg")
    one, two = album.tracks
    assert (one.id, one.file, one.title) == ("1", "01 - One.flac", "One")
    # Only what differs from the album is repeated for a track.
    assert (one.artist, one.date, one.genres) == ([], None, [])
    assert two.artist == ["Guest"]


@pytest.mark.parametrize(
    ("artists", "own_album_artist", "expected"),
    [
        ("Ann Ben Cem Dan", False, "Various Artists"),
        # Some taggers repeat the artist of the track as that of the album.
        ("Ann Ben Cem Dan", True, "Various Artists"),
        ("Ann Ann Ben Cem Dan Eve", False, "Ann"),
        ("Ann Ben Cem", False, "Ann"),
        ("Ann|feat.|Ben Ann|(ft.|Cem) Ann|featuring|Dan Ann Eve", False, "Ann"),
    ],
)
def test_the_artist_of_a_compilation(
    tmp_path: Path, artists: str, own_album_artist: bool, expected: str
) -> None:
    lib = Library(tmp_path)
    named = [a.replace("|", " ") for a in artists.split()]
    for i, artist in enumerate(named, start=1):
        own = artist if own_album_artist else None
        lib.add(f"X/Y/{i}.flac", f"T{i}", number=i, artist=artist, album_artist=own)
    file = lib.describe()["X/Y"].file
    assert file
    assert file.album.artist[0].startswith(expected)
    # Together with the album every track still has the artist of its tags.
    assert [t.artist or file.album.artist for t in file.album.tracks] == [
        [a] for a in named
    ]


def test_a_second_run_reads_and_changes_nothing(library: Library):
    library.describe()
    before = (library.root / "Band/First" / NAME).read_bytes()
    change = library.describe()["Band/First"]
    assert not change.writes and not change.problems and not library.read_files
    assert (library.root / "Band/First" / NAME).read_bytes() == before


def test_a_new_file_is_added_and_the_rest_kept(library: Library):
    library.describe()
    path = library.root / "Band/First" / NAME
    path.write_text(path.read_text().replace('title = "One"', 'title = "Eins"  # sic'))
    library.add("Band/First/03 - Three.flac", "Three", number=3)
    change = library.describe()["Band/First"]
    assert change.added == ["03 - Three.flac"]
    assert library.read_files == ["03 - Three.flac"]
    assert '"Eins"  # sic' in path.read_text()


def test_a_renamed_file_keeps_its_id(library: Library):
    library.describe()
    old = library.root / "Band/First/02 - Two.flac"
    old.unlink()
    library.add("Band/First/02 - Two (live).flac", "Two", number=2)
    change = library.describe()["Band/First"]
    assert change.renamed == [("02 - Two.flac", "02 - Two (live).flac")]
    assert ids(change)[1] == ("2", "02 - Two (live).flac")


def move(library: Library, files: dict[str, tuple[str, dict[str, object]]]) -> Change:
    """Replace files of Band/First by others with these titles and tags."""
    library.describe()
    for old in files:
        (library.root / "Band/First" / old).unlink()
    for new, tags in files.values():
        library.add(f"Band/First/{new}", **tags)  # pyright: ignore[reportArgumentType]
    return library.describe()["Band/First"]


def test_renumbered_files_keep_their_ids(library: Library):
    change = move(
        library,
        {
            "01 - One.flac": ("2 One.flac", {"title": "One", "number": 2}),
            "02 - Two.flac": ("1 Two.flac", {"title": "Two", "number": 1}),
        },
    )
    assert ids(change) == [("1", "2 One.flac"), ("2", "1 Two.flac")]
    assert not change.problems and not change.doubts


@pytest.mark.parametrize(
    ("title", "number"),
    [("TWO!", 2), ("Two (Remastered)", 2), ("Tow", 2), (None, 2), ("Two", None)],
)
def test_a_renamed_file_with_other_tags_keeps_its_id(
    library: Library, title: str | None, number: int | None
):
    tags: dict[str, object] = {"title": title, "number": number}
    change = move(library, {"02 - Two.flac": ("b.flac", tags)})
    assert ids(change)[1] == ("2", "b.flac")
    assert not change.problems and not change.doubts


def test_another_track_with_the_number_of_a_missing_one(library: Library):
    tags: dict[str, object] = {"title": "Something else", "number": 2}
    change = move(library, {"02 - Two.flac": ("b.flac", tags)})
    assert ids(change)[1:] == [("2", "02 - Two.flac"), ("2b", "b.flac")]
    [doubt] = change.doubts
    assert doubt.startswith("b.flac is entered as a new track")
    assert change.problems == ["02 - Two.flac is listed but not there"]


def test_two_new_files_with_the_title_of_a_missing_one(library: Library):
    library.describe()
    (library.root / "Band/First/02 - Two.flac").unlink()
    library.add("Band/First/a.flac", "Two", number=7)
    library.add("Band/First/b.flac", "Two", number=8)
    change = library.describe()["Band/First"]
    assert not change.renamed and len(change.added) == 2


def test_the_same_title_on_another_disc_is_another_track(library: Library):
    library.add("Band/Live/CD 1/01.flac", "Song", number=1, disc=1, album="Live")
    library.add("Band/Live/CD 2/01.flac", "Other", number=1, disc=2, album="Live")
    library.describe()
    (library.root / "Band/Live/CD 1/01.flac").unlink()
    library.add("Band/Live/CD 2/02.flac", "Song", number=2, disc=2, album="Live")
    change = library.describe()["Band/Live"]
    assert not change.renamed and change.added == ["CD 2/02.flac"]


def test_why_nothing_can_be_written(library: Library, monkeypatch: pytest.MonkeyPatch):
    assert why_read_only(library.root) is None
    allowed = {library.root / "Band"}
    monkeypatch.setattr("os.access", lambda path, mode: path in allowed)
    assert why_read_only(library.root) is None
    allowed.clear()
    assert "may not write there" in str(why_read_only(library.root))
    assert "cannot be read" in str(why_read_only(library.root / "none"))
    assert not list(library.root.rglob(NAME))


def test_a_missing_file_is_reported_and_kept(library: Library):
    library.describe()
    (library.root / "Band/First/02 - Two.flac").unlink()
    change = library.describe()["Band/First"]
    assert change.problems == ["02 - Two.flac is listed but not there"]
    assert not change.writes and len(ids(change)) == 2


def test_disc_folders_are_one_album(library: Library):
    library.add("Band/Double/CD 2/01.flac", "C", number=1, disc=2, album="Double")
    library.add("Band/Double/CD 1/01.flac", "A", number=1, disc=1, album="Double")
    library.add("Band/Double/CD 1/02.flac", "B", number=2, disc=1, album="Double")
    change = library.describe()["Band/Double"]
    assert ids(change) == [
        ("1-01", "CD 1/01.flac"),
        ("1-02", "CD 1/02.flac"),
        ("2-01", "CD 2/01.flac"),
    ]
    library.add("Band/Double/CD 3/01.flac", "D", number=1, disc=3, album="Double")
    again = library.describe()
    assert again["Band/Double"].added == ["CD 3/01.flac"]
    assert "Band/Double/CD 3" not in again


def test_an_album_below_an_album_with_files_is_its_own(library: Library):
    library.describe()
    library.add("Band/First/Bonus/01.flac", "Extra", number=1, album="Bonus")
    changes = library.describe()
    assert changes["Band/First/Bonus"].new
    assert not changes["Band/First"].writes


def test_a_disc_folder_added_to_a_described_album_keeps_its_file(library: Library):
    library.describe()
    file = library.root / "Band/First" / NAME
    before = file.read_text()
    library.add("Band/First/CD 1/01.flac", "Extra", number=1, album="Bonus")
    changes = library.describe()
    assert ids(changes["Band/First/CD 1"]) == [("1", "01.flac")]
    assert not changes["Band/First"].writes
    assert file.read_text() == before


def test_ids_are_unique_without_usable_track_numbers(library: Library):
    for name, number in (("a", 1), ("b", 1), ("c", None), ("d", None)):
        library.add(f"Band/Odd/{name}.flac", number=number, album="Odd")
    change = library.describe()["Band/Odd"]
    assert [i for i, _ in ids(change)] == ["1", "1b", "x1", "x2"]
    assert change.file and change.file.album.tracks[0].title == "a"


def test_without_disc_numbers_the_file_names_give_the_order(library: Library):
    for name, number in (("101", 1), ("102", 2), ("201", 1), ("202", 2)):
        library.add(f"Band/Two/{name}.flac", number=number, album="Two")
    assert ids(library.describe()["Band/Two"]) == [
        ("1", "101.flac"),
        ("2", "102.flac"),
        ("1b", "201.flac"),
        ("2b", "202.flac"),
    ]


@pytest.mark.parametrize(
    ("folder", "dates", "originals", "first", "edition", "tracks"),
    [
        # Year of the music in the folder name, that of the reissue in the tags
        ("Old (1984)", ("2008", "2008"), (None, None), "1984", "2008", (None, None)),
        ("Old (1984)", ("2008", "2009"), (None, None), "1984", "2008", (None, None)),
        # The other way round
        ("Old (1988)", ("1976", "1976"), (None, None), "1976", "1988", (None, None)),
        ("Old (2013)", ("2013", "2013"), ("1998-05", "1998-05"), "1998-05", "2013", None),
        # The same year: the more precise date
        ("Old (1972)", ("1972-02-14",) * 2, (None, None), "1972-02-14", None, None),
        ("Old", ("1972", "1972"), (None, None), "1972", None, None),
        # A compilation, whose tracks have dates of their own
        (
            "Best (1984)",
            ("1971-02", "1984"),
            (None, None),
            "1984",
            None,
            ("1971-02", None),
        ),
        ("Best (1968)", ("1968", "2002"), (None, None), "1968", None, (None, "2002")),
    ],
)
def test_the_first_release_and_the_edition(
    library: Library,
    folder: str,
    dates: tuple[str, str],
    originals: tuple[str | None, str | None],
    first: str,
    edition: str | None,
    tracks: tuple[str | None, str | None] | None,
):
    for i, (day, original) in enumerate(zip(dates, originals, strict=True), start=1):
        library.add(
            f"Band/{folder}/{i}.flac",
            number=i,
            album="Old",
            date=day,
            original_date=original,
        )
    change = library.describe()[f"Band/{folder}"]
    assert change.file
    album = change.file.album
    assert (album.date, album.edition_date) == (first, edition)
    assert tuple(t.date for t in album.tracks) == (tracks or (None, None))


@pytest.mark.parametrize(
    ("images", "cover"),
    [
        (["back.jpg", "Folder.jpg", "cover.png"], "cover.png"),
        (["Band - First.jpg"], "Band - First.jpg"),
        (["1 - cover.png", "1 - back cover.png"], "1 - cover.png"),
        (["discovery.jpg", "b.jpg"], None),
        (["Artwork/cd.jpg", "Artwork/folder.jpg"], "Artwork/folder.jpg"),
        (["Extras/cover.jpg"], None),
    ],
)
def test_the_cover(library: Library, images: list[str], cover: str | None):
    (library.root / "Band/First/Folder.jpg").unlink()
    for image in images:
        path = library.root / "Band/First" / image
        path.parent.mkdir(exist_ok=True)
        path.touch()
    change = library.describe()["Band/First"]
    assert change.file and change.file.album.cover == cover


def test_a_file_with_unreadable_tags_is_listed_by_its_name(library: Library):
    (library.root / "Band/First/03 - Three.flac").touch()
    change = library.describe()["Band/First"]
    assert change.file and change.file.album.tracks[2].title == "Three"
    assert "cannot read the tags of 03 - Three.flac" in change.problems[0]


def test_names_are_the_same_in_either_unicode_form(library: Library):
    library.add("Band/First/03 - Präludium.flac", "Präludium", number=3)
    library.describe()
    path = library.root / "Band/First" / NAME
    path.write_text(
        unicodedata.normalize("NFD", path.read_text("utf-8")), encoding="utf-8"
    )
    change = library.describe()["Band/First"]
    assert not change.writes and not change.problems


def test_a_broken_album_file_is_left_alone(library: Library):
    path = library.root / "Band/First" / NAME
    path.write_text("format = ")
    change = library.describe()["Band/First"]
    assert not change.writes and "not a valid TOML file" in change.problems[0]
    assert path.read_text() == "format = "


def test_an_image_whose_name_is_not_utf8_is_no_cover(
    library: Library, monkeypatch: pytest.MonkeyPatch
):
    # macOS does not allow such a name, so it is only added to the listing.
    (library.root / "Band/First/Folder.jpg").unlink()
    iterdir = Path.iterdir

    def listing(folder: Path) -> Iterator[Path]:
        yield from iterdir(folder)
        yield folder / "c\udcf6ver.jpg"

    monkeypatch.setattr(Path, "iterdir", listing)
    file = library.describe()["Band/First"].file
    assert file and file.album.cover is None
    assert (library.root / "Band/First" / NAME).is_file()


def test_a_copied_album_folder_is_reported(library: Library):
    library.describe()
    library.add("Band/Second/01 - One.flac", "One", number=1)
    library.add("Band/Second/02 - Two.flac", "Two", number=2)
    source = library.root / "Band/First" / NAME
    (library.root / "Band/Second" / NAME).write_text(source.read_text())
    assert "same id" in library.describe()["Band/Second"].problems[0]


def test_only_limits_the_run(library: Library):
    library.add("Other/Album/01.flac", "X", number=1)
    assert list(library.describe("Other")) == ["Other/Album"]


def test_only_with_a_disc_folder_of_a_described_album(library: Library):
    library.add("Band/Box/01.flac", "A", number=1, album="Box")
    library.add("Band/Box/CD 1/01.flac", "B", number=1, album="Extra")
    library.describe()
    file = library.root / "Band/Box" / NAME
    before = file.read_text()
    (library.root / "Band/Box/CD 1" / NAME).unlink()
    only = resolve_only(library.root, {Path("Band/Box/CD 1")})
    changes = library.describe(*map(str, only))
    assert not changes["Band/Box"].writes
    assert ids(changes["Band/Box/CD 1"]) == [("1", "01.flac")]
    assert file.read_text() == before


@pytest.mark.parametrize("described", ["Band/Box/01.flac", "Band/Box/CD 1/01.flac"])
def test_only_with_a_folder_deep_in_a_described_album(library: Library, described: str):
    library.add(described, "A", number=1, disc=1, album="Box")
    library.describe()
    library.add("Band/Box/Extras/CD 1/01.flac", "B", number=1, disc=1, album="Extra")
    only = resolve_only(library.root, {Path("Band/Box/Extras/CD 1")})
    changes = library.describe(*map(str, only))
    assert "Band/First" not in changes
    assert not any(c.renamed or c.problems for c in changes.values())
    first = ids(changes["Band/Box"])[0]
    assert first == ("1", Path(described).relative_to("Band/Box").as_posix())


def test_only_with_an_album_between_the_folder_and_a_described_one(library: Library):
    library.add("Band/Box/CD 1/01.flac", "A", number=1, album="Box")
    library.describe()
    library.add("Band/Box/Live/01.flac", "B", number=1, album="Live")
    (library.root / "Band/Box/Live" / NAME).write_text(
        'format = 1\nid = "abcdefgh"\ntitle = "Live"\nartist = "Band"\n'
    )
    library.add("Band/Box/Live/Extra/01.flac", "C", number=1, album="Extra")
    change = library.describe("Band/Box/Live")["Band/Box"]
    assert not change.renamed and not change.problems
    assert ids(change)[0] == ("1", "CD 1/01.flac")


def test_only_with_a_wrong_folder(library: Library, caplog: pytest.LogCaptureFixture):
    root = str(library.root)
    for folder in ("None", "..", "."):
        assert main(["--library", root, "describe", "--only", folder]) == 2
    assert all(r.getMessage().startswith("--only ") for r in caplog.records)
    assert len(caplog.records) == 3
    assert not list(library.root.rglob(NAME))


def test_dry_run_and_output(
    library: Library, tmp_path_factory: pytest.TempPathFactory, capsys
):
    # The files are empty, so mutagen cannot read them: exit code 1.
    root = str(library.root)
    assert main(["--library", root, "describe", "-n"]) == 1
    assert capsys.readouterr().out.startswith("dry run, nothing written: 1 album: 1")
    assert not list(library.root.rglob(NAME))
    target = tmp_path_factory.mktemp("out")
    assert main(["--library", root, "describe", "-o", str(target)]) == 1
    assert (target / "Band/First" / NAME).is_file()
    assert not list(library.root.rglob(NAME))
    assert main(["--library", root + "/none", "describe"]) == 2
