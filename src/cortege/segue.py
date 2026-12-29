"""How one track goes over into the next."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from .levels import SILENT, STEPS, Levels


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


class Segue(Protocol):
    def join(self, one: Piece, two: Piece) -> Joint: ...


class Append:
    """Both as they are in their files, one after the other."""

    def join(self, one: Piece, two: Piece) -> Joint:
        return Joint(one.length, 0.0)


class Blend:
    """Without the silence after the one and before the other. A file that was not
    measured is played as it is."""

    def join(self, one: Piece, two: Piece) -> Joint:
        return Joint(heard_until(one), heard_from(two))


def choose(one: Piece, two: Piece) -> Segue:
    """The one place that decides how two neighbours are joined."""
    return Append() if two.follows(one) else Blend()


def heard_from(piece: Piece) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return 0.0
    return levels.first + steps_before(levels.head, levels.loudness - SILENT) / STEPS


def heard_until(piece: Piece) -> float:
    levels = piece.levels
    if levels is None or levels.loudness is None:
        return piece.length
    return levels.last - steps_before(levels.tail[::-1], levels.loudness - SILENT) / STEPS


def steps_before(levels: Sequence[float], limit: float) -> int:
    """How many levels there are before the first one above the limit; 0 if there is none,
    because a track is rather played too long than cut."""
    return next((i for i, level in enumerate(levels) if level > limit), 0)
