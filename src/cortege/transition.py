"""The change from one track to the next as a short file of its own.

The end of the one and the beginning of the other are joined as in a channel. A browser
cannot do this itself: Safari does not find the place in a FLAC file that it is told to
play from, and it loads the second track only when the first one has ended.
"""

import hashlib
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .sender import FFMPEG, RATE

KEPT = 50  # files in the cache, about 1 MB each
TIMEOUT = 30.0  # seconds


class TransitionError(Exception):
    pass


@dataclass(frozen=True)
class Side:
    """One of the two tracks."""

    path: Path
    duration: float
    gain: float  # dB


def transition(one: Side, two: Side, seconds: float, cache: Path) -> Path:
    """Return an M4A file with the last seconds of one and the first ones of two.

    An existing file for the same sound is returned as it is.
    """
    folder = cache / "transitions"
    target = folder / f"{key(one, two, seconds)}.m4a"
    if target.exists():
        return target
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as work:
        made = Path(work) / "sound.m4a"
        try:
            subprocess.run(
                command(one, two, seconds, made),
                check=True,
                capture_output=True,
                timeout=TIMEOUT,
            )
        except subprocess.CalledProcessError as e:
            raise TransitionError(e.stderr.decode(errors="replace").strip()) from e
        except subprocess.TimeoutExpired as e:
            raise TransitionError(f"not finished after {TIMEOUT:.0f} s") from e
        made.replace(target)
    clean(folder)
    return target


def key(one: Side, two: Side, seconds: float) -> str:
    parts = [f"{seconds}"]
    for side in (one, two):
        stat = side.path.stat()
        parts += [str(side.path), f"{stat.st_mtime_ns} {stat.st_size} {side.gain}"]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:32]


def command(one: Side, two: Side, seconds: float, target: Path) -> list[str]:
    start = max(0.0, one.duration - seconds)
    form = f"aresample={RATE},aformat=sample_fmts=s16:channel_layouts=stereo"
    graph = (
        f"[0:a:0]volume={one.gain:.2f}dB,{form}[one];"
        f"[1:a:0]volume={two.gain:.2f}dB,{form}[two];"
        "[one][two]concat=n=2:v=0:a=1[both]"
    )
    return [
        *FFMPEG,
        *("-ss", f"{start:.3f}", "-i", f"file:{one.path}"),
        *("-t", f"{seconds:.3f}", "-i", f"file:{two.path}"),
        *("-filter_complex", graph, "-map", "[both]", "-map_metadata", "-1"),
        *("-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", f"file:{target}"),
    ]


def clean(folder: Path) -> None:
    """Keep the newest files only."""
    files = [(p.stat().st_mtime, p) for p in folder.glob("*.m4a")]
    for _, path in sorted(files, reverse=True)[KEPT:]:
        path.unlink(missing_ok=True)
