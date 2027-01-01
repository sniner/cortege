"""Reading what cortege needs to know about an audio file besides its tags."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from threnody import Stream, TextTags, open_audio, stream_of, text_tags

NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Gain:
    """ReplayGain values: the change in dB and the highest sample, 1.0 is full scale."""

    track: float | None = None
    track_peak: float | None = None
    album: float | None = None
    album_peak: float | None = None


@dataclass(frozen=True)
class Audio:
    stream: Stream
    gain: Gain = Gain()


Reader = Callable[[Path], Audio]


def read(path: Path) -> Audio:
    """Raises TagError if the file cannot be read as audio."""
    file = open_audio(path)
    return Audio(stream_of(file), gain_of(text_tags(file.tags)))


def gain_of(tags: TextTags) -> Gain:
    def number(name: str) -> float | None:
        values = tags.get(f"replaygain_{name}")
        found = NUMBER_RE.match(values[0].strip()) if values else None
        value = float(found[0]) if found else None
        return value if value is not None and math.isfinite(value) else None

    return Gain(
        number("track_gain"),
        number("track_peak"),
        number("album_gain"),
        number("album_peak"),
    )
