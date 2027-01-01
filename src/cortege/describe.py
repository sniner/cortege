"""Writing an album.toml for every album of the library, from the tags of its files."""

import concurrent.futures
import logging
import os
import re
import secrets
from collections import Counter
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import TypeVar

from threnody import (
    FolderTags,
    Reader,
    TagError,
    Tags,
    find_audio_folders,
    group_albums,
    name_key,
    nfc,
    parse_path,
    read_audio,
)

from .albumfile import NAME, Album, AlbumFile, AlbumFileError, Track
from .scan import Progress

# Without letters and digits that are easily mistaken for one another.
ID_CHARACTERS = "23456789abcdefghjkmnpqrstuvwxyz"
COVER_NAMES = ("cover", "folder", "front")
COVER_WORD_RE = re.compile(r"(?<![a-z])(?:cover|front)(?![a-z])", re.IGNORECASE)
COVER_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
ART_FOLDERS = ("art", "artwork", "cover", "covers", "scans")
VARIOUS = "Various Artists"
GUEST_RE = re.compile(r"\s+[(\[]?(?:feat|ft|featuring)\b.*", re.IGNORECASE)
DISC_FOLDER_RE = re.compile(r"(?:CD|Disc|Disk) ?(\d+)", re.IGNORECASE)
NUMBER_RE = re.compile(r"^\s*(?:\d+-)?\d+\s*[-._]*\s*")
SIMILAR = 0.6  # the least ratio of two titles that are taken for versions of one

log = logging.getLogger(__name__)

H = TypeVar("H", bound=Hashable)


@dataclass
class Change:
    """What becomes of the album.toml of one album."""

    folder: Path  # relative to the library
    file: AlbumFile | None = None  # None if it could not be read
    new: bool = False
    added: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    # New files that could be renamed ones, but were not taken for that.
    doubts: list[str] = field(default_factory=list)

    @property
    def writes(self) -> bool:
        return self.file is not None and bool(self.new or self.added or self.renamed)


@dataclass
class Found:
    """An audio file without an entry in an album.toml yet."""

    file: str  # relative to the album folder
    tags: Tags
    problem: str | None = None


def describe(
    library: Path,
    *,
    only: frozenset[Path] = frozenset(),
    jobs: int = 4,
    progress: Progress = lambda step, done, total: None,
    read: Reader = read_audio,
) -> list[Change]:
    """Return the album.toml files to write, one Change per album of the library.

    Nothing is written. Existing entries are kept as they are; only files that no
    entry names are read and added. A folder in only that is inside an album with an
    album.toml stands for the folder of that album.
    """
    log.info("step 1 of 2: looking for albums in %s", library)
    progress("looking for new music", 0, 0)
    discovery = find_audio_folders(library, only=whole_albums(library, only))
    folders = discovery.folders
    known, unknown = split_known(library, folders)
    changes = {album: open_known(library, album) for album in known}

    wanted: dict[Path, list[str]] = {folder: folders[folder] for folder in unknown}
    for album, discs in known.items():
        if (file := changes[album].file) is None:
            continue
        listed = {nfc(t.file) for t in file.album.tracks}
        for disc in discs:
            names = [n for n in folders[disc] if nfc(rel(album, disc, n)) not in listed]
            if names:
                wanted[disc] = names
    count = sum(map(len, wanted.values()))
    log.info("step 2 of 2: reading the tags of %s without an entry", files(count))
    tags = read_tags(library, wanted, jobs, progress, read)

    for album, discs in known.items():
        if changes[album].file is not None:
            found = found_in(album, discs, wanted, tags)
            complete(changes[album], found, present(album, discs, folders))
    grouped = group_albums({f: folder_tags(wanted[f], f, tags) for f in unknown})
    albums: dict[Path, list[Path]] = {}
    for folder, album in grouped.items():
        # group_albums does not get the folders that have an album.toml. If one of them
        # is the folder above and has audio files, this folder is not a disc of it.
        albums.setdefault(folder if album in folders else album, []).append(folder)
    for album, discs in albums.items():
        found = found_in(album, discs, wanted, tags)
        changes[album] = create(library, album, discs, found)
    for folder, reason in discovery.unreadable.items():
        changes.setdefault(folder, Change(folder)).problems.append(reason)
    check_ids(changes.values())
    return [changes[folder] for folder in sorted(changes)]


def whole_albums(library: Path, only: frozenset[Path]) -> frozenset[Path]:
    """Widen each folder to the topmost one above it that has an album.toml.

    If only a part of such an album is searched, its other files look as if they were
    gone, and new files with the same numbers take the place of their entries.
    """
    wide: set[Path] = set()
    for folder in only:
        above = [p for p in folder.parents if p != Path()]
        found = [p for p in above if (library / p / NAME).is_file()]
        if found:
            log.info("%s: taking %s as a whole, it has an %s", folder, found[-1], NAME)
        wide.add(found[-1] if found else folder)
    return frozenset(p for p in wide if wide.isdisjoint(p.parents))


def split_known(
    library: Path, folders: dict[Path, list[str]]
) -> tuple[dict[Path, list[Path]], list[Path]]:
    """Return the folders that belong to an album with an album.toml, by album,
    and the others.

    A folder without an album.toml belongs to the album of a folder above it only
    if that one holds no audio files itself. Otherwise it is an album of its own,
    as group_albums has it.
    """
    described: dict[Path, bool] = {}

    def has_file(folder: Path) -> bool:
        if folder not in described:
            described[folder] = (library / folder / NAME).is_file()
        return described[folder]

    known: dict[Path, list[Path]] = {}
    unknown: list[Path] = []
    for folder in folders:
        above = (p for p in folder.parents if p != Path() and p not in folders)
        album = folder if has_file(folder) else next(filter(has_file, above), None)
        if album is None:
            unknown.append(folder)
        else:
            known.setdefault(album, []).append(folder)
    return known, unknown


def open_known(library: Path, album: Path) -> Change:
    change = Change(album)
    try:
        change.file = AlbumFile.read(library / album / NAME)
    except (AlbumFileError, OSError) as e:
        change.problems.append(f"{NAME}: {e}")
    return change


def read_tags(
    library: Path,
    wanted: dict[Path, list[str]],
    jobs: int,
    progress: Progress,
    read: Reader,
) -> dict[Path, Found]:
    """Return tags and problems by the path of the file in the library."""

    def one(path: Path) -> Found:
        try:
            return Found(path.name, read(library / path).tags)
        except (TagError, OSError) as e:
            return Found(path.name, Tags(), f"cannot read the tags of {path.name}: {e}")

    paths = [folder / name for folder, names in wanted.items() for name in names]
    tags: dict[Path, Found] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for path, found in zip(paths, pool.map(one, paths), strict=True):
            if len(tags) % 20 == 0:
                progress("reading the tags of new files", len(tags), len(paths))
            tags[path] = found
    return tags


def rel(album: Path, folder: Path, name: str) -> str:
    return (folder / name).relative_to(album).as_posix()


def present(album: Path, discs: list[Path], folders: dict[Path, list[str]]) -> set[str]:
    return {nfc(rel(album, disc, name)) for disc in discs for name in folders[disc]}


def found_in(
    album: Path,
    discs: list[Path],
    wanted: dict[Path, list[str]],
    tags: dict[Path, Found],
) -> list[Found]:
    return [
        Found(rel(album, disc, name), tags[disc / name].tags, tags[disc / name].problem)
        for disc in discs
        for name in wanted.get(disc, [])
    ]


def folder_tags(names: list[str], folder: Path, tags: dict[Path, Found]) -> FolderTags:
    every = [tags[folder / name].tags for name in names]
    return FolderTags.of(
        (t.album for t in every),
        (t.musicbrainz_album_id for t in every),
    )


def create(library: Path, folder: Path, discs: list[Path], found: list[Found]) -> Change:
    every = [f.tags for f in found]
    named = parse_path(folder, [d.relative_to(folder) for d in discs])
    dates = album_dates(every, named.year)
    album = Album(
        id="".join(secrets.choice(ID_CHARACTERS) for _ in range(8)),
        title=most_common(t.album for t in every) or named.title,
        artist=album_artist(every) or [folder.parts[0]],
        date=dates.first,
        edition_date=dates.edition,
        genres=list(most_common(tuple(t.genres) or None for t in every) or ()),
        cover=find_cover(library, folder, discs),
        musicbrainz=most_common(t.musicbrainz_album_id for t in every)
        or named.musicbrainz_id,
    )
    change = Change(folder, AlbumFile(album), new=True)
    add(change, album, found)
    return change


def complete(change: Change, found: list[Found], present: set[str]) -> None:
    """Add the files found to an existing album.toml.

    A new file that is the renamed one of an entry whose file is gone takes its place,
    so the id stays valid.
    """
    assert change.file is not None
    album = change.file.album
    missing = {t.id: t for t in album.tracks if nfc(t.file) not in present}
    several = any(t.disc for t in album.tracks)
    for f, track in renamed(found, missing, several):
        change.renamed.append((track.file, f.file))
        track.file = f.file
        found = [other for other in found if other is not f]
        del missing[track.id]
    for f in found:
        if track := missing.get(plain_id(f, several) or ""):
            change.doubts.append(
                f"{f.file} is entered as a new track: it has the number of {track.file}, "
                "which is not there, but another title"
            )
    add(change, album, found)
    change.problems += [f"{t.file} is listed but not there" for t in missing.values()]


def renamed(
    found: list[Found], missing: dict[str, Track], several: bool
) -> list[tuple[Found, Track]]:
    """Pair new files with the entries, by id, whose files are gone.

    The title decides before the number: if the tracks of an album got other numbers,
    each file has the number of another entry. The number alone is enough if the file
    has no title, and the title may have been corrected.
    """
    left, entries = list(found), dict(missing)
    pairs: list[tuple[Found, Track]] = []

    def pair(choose: Callable[[Found], Track | None]) -> None:
        for f in list(left):
            if track := choose(f):
                pairs.append((f, track))
                del entries[track.id]
                left[:] = [other for other in left if other is not f]

    def by_number(f: Found) -> Track | None:
        return entries.get(plain_id(f, several) or "")

    def same_title(f: Found) -> Track | None:
        track = by_number(f)
        title = f.tags.title
        return track if track and title and plain(title) == plain(track.title) else None

    def place(title: str | None, disc: int | None) -> tuple[str, int | None] | None:
        return (plain(title), disc if several else None) if title else None

    def only_title(f: Found) -> Track | None:
        wanted = place(f.tags.title, disc_of(f))
        if (
            wanted is None
            or sum(place(o.tags.title, disc_of(o)) == wanted for o in left) > 1
        ):
            return None
        same = [t for t in entries.values() if place(t.title, t.disc) == wanted]
        return same[0] if len(same) == 1 else None

    def similar_title(f: Found) -> Track | None:
        track = by_number(f)
        title = f.tags.title
        return track if track and (not title or similar(title, track.title)) else None

    for choose in (same_title, only_title, similar_title):
        pair(choose)
    return pairs


def plain(title: str) -> str:
    """Only the letters and digits, without case."""
    key = name_key(title)
    return "".join(c for c in key if c.isalnum()) or key


def similar(one: str, other: str) -> bool:
    """Whether one may be a corrected form of the other, or has an addition such as
    "(Remastered)"."""
    a, b = plain(one), plain(other)
    if a.startswith(b) or b.startswith(a):
        return True
    return SequenceMatcher(None, a, b).ratio() >= SIMILAR


def add(change: Change, album: Album, found: list[Found]) -> None:
    """Append tracks for the files found, in the order of disc and track number."""
    discs = {disc_of(f) for f in found} | {t.disc for t in album.tracks}
    several = len(discs - {None}) > 1
    found = in_order(found)
    taken = {t.id for t in album.tracks}
    year = int(album.date[:4]) if album.date and album.date[:4].isdigit() else None
    dated = has_own_dates([f.tags for f in found], year)
    for f in found:
        track = make_track(f, album, several, dated)
        track.id = free_id(plain_id(f, several), taken)
        taken.add(track.id)
        album.tracks.append(track)
        if f.problem:
            change.problems.append(f.problem)
        if not change.new:
            change.added.append(f.file)


def in_order(found: list[Found]) -> list[Found]:
    """Sort by disc and track number, or by file name if numbers occur twice: then
    the tags do not say which disc a track is on, but the file names often do."""
    places = [(disc_of(f), f.tags.number) for f in found if f.tags.number]
    if len(set(places)) < len(places):
        return sorted(found, key=lambda f: f.file)
    last = 1 << 16
    return sorted(
        found, key=lambda f: (disc_of(f) or last, f.tags.number or last, f.file)
    )


def make_track(f: Found, album: Album, several: bool, dated: bool) -> Track:
    artist = names(f.tags, "artist")
    performer = [n for n in names(f.tags, "performer") if n not in artist]
    own_date = date(f.tags) if dated else None
    return Track(
        id="",
        file=f.file,
        title=f.tags.title or title_from(f.file),
        disc=disc_of(f) if several else None,
        artist=[] if artist == album.artist else artist,
        composer=names(f.tags, "composer"),
        performer=performer,
        conductor=names(f.tags, "conductor"),
        date=None if own_date == album.date else own_date,
        genres=[] if f.tags.genres == album.genres else f.tags.genres,
    )


def plain_id(f: Found, several: bool) -> str | None:
    if f.tags.number is None:
        return None
    disc = disc_of(f)
    return f"{disc}-{f.tags.number:02}" if several and disc else str(f.tags.number)


def free_id(wanted: str | None, taken: set[str]) -> str:
    """Return wanted, or wanted with a letter or number to tell it from the others."""
    if wanted is None:
        return next(i for n in range(1, 1 << 16) if (i := f"x{n}") not in taken)
    if wanted not in taken:
        return wanted
    letters = (f"{wanted}{c}" for c in "bcdefghijklmnopqrstuvwxyz")
    more = (f"{wanted}z{n}" for n in range(1, 1 << 16))
    return next(i for source in (letters, more) for i in source if i not in taken)


def disc_of(f: Found) -> int | None:
    if f.tags.disc is not None:
        return f.tags.disc
    match = DISC_FOLDER_RE.fullmatch(Path(f.file).parent.name)
    return int(match.group(1)) if match else None


def title_from(file: str) -> str:
    stem = Path(file).stem
    return NUMBER_RE.sub("", stem).strip() or stem


def date(tags: Tags) -> str | None:
    return tags.original_date or tags.date


def names(tags: Tags, role: str) -> list[str]:
    return [name for r, name in tags.credits if r == role]


def album_artist(every: list[Tags]) -> list[str]:
    """Return the artist of an album from its tags, or nothing if they name none.

    Many taggers leave out the album artist of a compilation, or repeat the artist of
    each track in it.
    """
    for role in ("album_artist", "artist"):
        if found := [tuple(n) for t in every if (n := names(t, role))]:
            is_mixed = shared_most(found) * 3 < len(found)
            return [VARIOUS] if is_mixed else list(most_common(found) or ())
    return []


def shared_most(artists: list[tuple[str, ...]]) -> int:
    """How many tracks the artist with the most tracks has, also with guests."""
    counts = Counter(n for a in artists for n in {GUEST_RE.sub("", n) for n in a})
    return max(counts.values())


def most_common(values: Iterable[H | None]) -> H | None:
    counts = Counter(v for v in values if v is not None)
    return counts.most_common(1)[0][0] if counts else None


@dataclass(frozen=True)
class Dates:
    first: str | None  # when the music was first released
    edition: str | None  # when this edition was, if in a later year


def album_dates(every: list[Tags], year: int | None) -> Dates:
    """Tell the first release from that of the edition at hand.

    Tags and folder name both may have either of them. As no edition is older than
    the first one, the earliest is taken for the first release. The dates of the
    tracks say nothing about the album if they differ, as on a compilation.
    """
    named = str(year) if year else None
    known = [d for d in (most_common(t.original_date for t in every), named) if d]
    if not has_own_dates(every, year):
        known += [d for d in [most_common(t.date for t in every)] if d]
    if not known:
        return Dates(most_common(map(date, every)), None)
    first = min(d[:4] for d in known)
    last = max(d[:4] for d in known)

    def longest(year: str) -> str:
        return max((d for d in known if d[:4] == year), key=len)

    return Dates(longest(first), longest(last) if last != first else None)


def has_own_dates(every: list[Tags], year: int | None) -> bool:
    """Whether the dates of the tracks are those of the recordings: they differ and
    are not all later than the album, as those of a remastered edition are."""
    dates = {d for t in every if (d := date(t))}
    return len(dates) > 1 and not (year and min(dates)[:4] > str(year))


def find_cover(library: Path, folder: Path, discs: list[Path]) -> str | None:
    """Return the cover, relative to folder: a file with one of the usual names, or
    else the only image or one that is called cover or front, or else the same in a
    folder for artwork."""
    places = [folder, *(d for d in discs if d != folder)]
    images = [(place, images_in(library / place)) for place in places]
    try:
        below = sorted(p for p in (library / folder).iterdir() if p.is_dir())
    except OSError:
        below = []
    art = [
        (folder / p.name, images_in(p)) for p in below if p.name.lower() in ART_FOLDERS
    ]
    for candidates in (images, art):
        for choose in (usual_cover, likely_cover):
            for place, found in candidates:
                if name := choose(found):
                    return rel(folder, place, name)
    return None


def images_in(folder: Path) -> list[str]:
    """Names that are not valid UTF-8 are left out, album.toml cannot hold them."""
    try:
        found = [p.name for p in folder.iterdir() if not p.name.startswith(".")]
    except OSError:
        return []
    images = (n for n in found if Path(n).suffix.lower() in COVER_SUFFIXES)
    return sorted(n for n in images if is_utf8(n))


def is_utf8(name: str) -> bool:
    """Python lists the bytes of a name that are not UTF-8 as surrogates."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def usual_cover(images: list[str]) -> str | None:
    by_name = {name.lower(): name for name in images}
    usual = (n + s for n in COVER_NAMES for s in COVER_SUFFIXES)
    return next((by_name[name] for name in usual if name in by_name), None)


def likely_cover(images: list[str]) -> str | None:
    if len(images) == 1:
        return images[0]
    named = [n for n in images if COVER_WORD_RE.search(n) and "back" not in n.lower()]
    return min(named, key=len, default=None)


def check_ids(changes: Iterable[Change]) -> None:
    """Report albums with the same id, as after copying an album folder."""
    first: dict[str, Path] = {}
    for change in changes:
        if change.file is None:
            continue
        other = first.setdefault(change.file.album.id, change.folder)
        if other != change.folder:
            change.problems.append(
                f"{NAME} has the same id as the one in {other}; if this folder is a "
                f"copy, delete its {NAME} and run this command again"
            )


def save(change: Change, target: Path) -> None:
    """Write the album.toml of a change below target, usually the library. Raises
    OSError."""
    assert change.file is not None
    path = target / change.folder / NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    change.file.save(path)


def why_read_only(library: Path) -> str | None:
    """Return why no album.toml can be written into the library, or None if it can.

    Nothing is written to find this out. Single folders may still refuse it.
    """
    try:
        if os.statvfs(library).f_flag & os.ST_RDONLY:
            return (
                'it is mounted read-only; with Docker, remove ":ro" from the folder of '
                "the music and create the container again"
            )
        # The folder above all others often belongs to somebody else.
        places = [library, *(p for p in library.iterdir() if p.is_dir())]
    except OSError as e:
        return f"it cannot be read ({e.strerror or e})"
    if any(os.access(p, os.W_OK | os.X_OK) for p in places):
        return None
    return (
        f"user {os.getuid()} may not write there; run cortege as the owner of the music"
    )


def files(count: int) -> str:
    return f"{count:,} file" if count == 1 else f"{count:,} files"
