"""Reading what cortege needs to know about an audio file besides its tags."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import mutagen
from mutagen.id3 import ID3
from mutagen.mp4 import MP4Tags
from threnody.tags import Stream, TagError, stream_of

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
    """Raises TagError if the file cannot be read as audio, and OSError."""
    try:
        file = mutagen.File(path)
    except mutagen.MutagenError as e:
        raise TagError(str(e) or type(e).__name__) from e
    if file is None:
        raise TagError("not an audio file mutagen can read")
    return Audio(stream_of(file), gain_of(texts(file.tags)))


def texts(tags: object) -> dict[str, str]:
    """The free-form tags with their names in lower case, whatever the format."""
    if isinstance(tags, ID3):
        return {f.desc.lower(): str(f) for f in tags.getall("TXXX")}
    if isinstance(tags, MP4Tags):
        return {
            k.rsplit(":", 1)[-1].lower(): bytes(v[0]).decode("utf-8", "replace")
            for k, v in tags.items()
            if k.startswith("----:") and v
        }
    if tags is None:
        return {}
    pairs: list[tuple[str, str]] = list(tags)  # pyright: ignore[reportArgumentType]
    return {k.lower(): v for k, v in pairs if isinstance(v, str)}


def gain_of(tags: dict[str, str]) -> Gain:
    def number(name: str) -> float | None:
        found = NUMBER_RE.match(tags.get(f"replaygain_{name}", "").strip())
        value = float(found[0]) if found else None
        return value if value is not None and math.isfinite(value) else None

    return Gain(
        number("track_gain"),
        number("track_peak"),
        number("album_gain"),
        number("album_peak"),
    )
