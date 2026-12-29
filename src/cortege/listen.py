"""Listening to a track, or to the change from one to the next, outside of a channel.

The sound comes from the same Source as that of a channel, so the change is what a channel
would play. It is sent as WAV: every moment has a fixed place in it, so a browser can
begin anywhere, and the sound is made while it is being sent.
"""

import sqlite3
import struct
from collections.abc import Generator, Sequence
from itertools import chain, repeat
from pathlib import Path

from .pcm import FRAME, RATE
from .radio import find_file
from .segue import Blending
from .sender import CHUNK, Source
from .stations import split
from .timeline import Plays

HEADER = 44  # bytes


class NotPlayable(Exception):
    """A track that is not there or cannot be decoded."""


class Excerpt:
    """A part of some plays as a WAV file that is not stored anywhere."""

    def __init__(self, source: Source, start: float, end: float) -> None:
        self._source = source
        self._start = start
        self._length = round((end - start) * RATE) * FRAME
        self.size = HEADER + self._length

    def read(self, first: int, end: int) -> Generator[bytes]:
        """The bytes from first up to end. Raises NotPlayable at the beginning of the
        file if there is no sound."""
        frame, skip = divmod(max(first - HEADER, 0), FRAME)
        left = end - max(first, HEADER)
        sound = self._source.pcm(self._start + frame / RATE)
        try:
            if first < HEADER:
                begin = next(sound, b"")
                if not begin or self._source.plays.all()[0].failed:
                    raise NotPlayable("there is no sound")
                yield header(self._length)[first:end]
                sound_on = chain([begin], sound)
            else:
                sound_on = sound
            # The catalog may give a track more length than it has.
            for data in chain(sound_on, repeat(bytes(CHUNK))):
                if left <= 0:
                    break
                part = data[skip : skip + left]
                skip = 0
                left -= len(part)
                yield part
        finally:
            sound.close()


def header(length: int) -> bytes:
    form = struct.pack("<HHIIHH", 1, 2, RATE, RATE * FRAME, FRAME, 16)
    return struct.pack(
        "<4sI4s4sI16s4sI",
        *(b"RIFF", HEADER - 8 + length, b"WAVE"),
        *(b"fmt ", 16, form, b"data", length),
    )


def excerpt(
    con: sqlite3.Connection,
    library: Path,
    tracks: Sequence[str],
    edge: float | None = None,
    blending: Blending = Blending.NORMAL,
) -> Excerpt:
    """The tracks one after the other, or only edge seconds on both sides of the change
    from the first to the second. Raises NotPlayable."""
    paths = {track: find_file(con, library, *split(track)) for track in tracks}
    plays = Plays.of(con, "listening", tracks, blending)
    planned = plays.all()
    if len(planned) < len(tracks) or None in paths.values():
        raise NotPlayable("the file is not there")
    source = Source(plays, lambda play: paths[play.track], lambda: None)
    start, end = 0.0, planned[-1].end
    if edge is not None:
        change = planned[1].start
        start, end = max(start, change - edge), min(end, change + edge)
    return Excerpt(source, start, end)
