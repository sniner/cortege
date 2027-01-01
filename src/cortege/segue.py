"""How one track goes over into the next."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .levels import SILENT, STEPS, Levels


class Blending(StrEnum):
    """How early the next track begins, chosen for each playlist."""

    TIGHT = "tight"
    NORMAL = "normal"
    LOOSE = "loose"
    OFF = "off"  # not before the end of the file


# dB below the loudness of a track, where it has faded away for a listener
QUIET = {Blending.TIGHT: 10.0, Blending.NORMAL: 15.0, Blending.LOOSE: 20.0}
LONGEST = 8.0  # seconds in which two tracks are heard
# A track that begins quieter than this, in dB below its loudness, seems to begin late.
# What is that quiet for longer is an intro that should be heard, so only a part of it is
# played under the track before.
FAINT = 20.0
EARLY = 2.0  # seconds


@dataclass(frozen=True)
class Piece:
    """What there is to know about a track, or a clip, to join it with another one."""

    length: float  # seconds of the file
    album: str = ""  # its id, empty for a clip
    position: int = 0  # on the album
    levels: Levels | None = None  # if the file was measured

    def follows(self, other: "Piece") -> bool:
        """Whether it comes right after the other one on their album."""
        return bool(self.album) and (self.album, self.position) == (
            other.album,
            other.position + 1,
        )


@dataclass(frozen=True)
class Joint:
    end: float  # seconds from the beginning of the file, where the one ends
    begin: float  # the same for the other, where that begins
    overlap: float = 0.0  # seconds in which both are heard


class Segue(Protocol):
    def join(self, one: Piece, two: Piece) -> Joint: ...


class Append:
    """Both as they are in their files, one after the other."""

    def join(self, one: Piece, two: Piece) -> Joint:
        return Joint(one.length, 0.0)


@dataclass(frozen=True)
class Blend:
    """Without the silence after the one and before the other, and the other begins when
    the one has become quiet for good, or earlier by its own quiet beginning. Neither is
    made quieter than it is in its file. A file that was not measured is played as it is,
    and nothing else is heard with it."""

    quiet: float = QUIET[Blending.NORMAL]
    longest: float = LONGEST

    def join(self, one: Piece, two: Piece) -> Joint:
        end, begin = heard_until(one), heard_from(two)
        # With no more than half of each, there are never three of them at a time.
        half = min(end - heard_from(one), heard_until(two) - begin) / 2
        early = min(loud_from(two) - begin, EARLY) if one.levels else 0.0
        faded = end - loud_until(one, self.quiet)
        overlap = min(faded + early, self.longest, half)
        return Joint(end, begin, max(overlap, 0.0))


def choose(one: Piece, two: Piece, blending: Blending = Blending.NORMAL) -> Segue:
    """The one place that decides how two neighbours are joined."""
    if blending is Blending.OFF or two.follows(one):
        return Append()
    if not (one.album and two.album):
        return Blend(longest=0.0)  # nobody would understand an announcement over music
    return Blend(QUIET[blending])


def heard_from(piece: Piece) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return 0.0
    return levels.first + steps_before(levels.head, levels.loudness - SILENT) / STEPS


def loud_from(piece: Piece) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return 0.0
    limit = levels.loudness - FAINT
    steps = next((i for i, x in enumerate(levels.head) if x > limit), len(levels.head))
    return levels.first + steps / STEPS


def heard_until(piece: Piece) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return piece.length
    return back(levels, steps_before(levels.tail[::-1], levels.loudness - SILENT))


def loud_until(piece: Piece, quiet: float) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return piece.length
    limit = levels.loudness - quiet
    steps = next((i for i, x in enumerate(levels.tail[::-1]) if x > limit), None)
    return back(levels, len(levels.tail) if steps is None else steps)


def back(levels: Levels, steps: int) -> float:
    """The moment so many steps before the last sound. The last step of a file is shorter
    than the others, so they are counted from where it would have ended."""
    end = math.ceil(levels.last * STEPS - 1e-6)
    return min((end - steps) / STEPS, levels.last)


def steps_before(levels: Sequence[float], limit: float) -> int:
    """How many levels there are before the first one above the limit; 0 if there is none,
    because a track is rather played too long than cut."""
    return next((i for i, level in enumerate(levels) if level > limit), 0)
