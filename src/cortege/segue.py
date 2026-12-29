"""How one track goes over into the next."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Piece:
    """What there is to know about a track, or a clip, to join it with another one."""

    length: float  # seconds of the file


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


def choose(one: Piece, two: Piece) -> Segue:
    """The one place that decides how two neighbours are joined."""
    return Append()
