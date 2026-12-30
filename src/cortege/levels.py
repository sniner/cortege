"""Measuring how loud a track is from its first moment to its last.

What a channel makes of that is decided elsewhere. Only what was measured is stored, so
other limits do not need another look at the files.
"""

import math
import re
import sqlite3
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from .pcm import FFMPEG, RATE

VERSION = 1  # of the measurement; with another one all files are measured again
STEPS = 10  # per second
EDGE = 30 * STEPS  # steps that are kept of the beginning and of the end
FLOOR = -70.0  # dB; below this there is nothing but noise
LOUD = 10.0  # dB below the average; what is quieter does not count for the loudness
SILENT = 45.0  # dB below the loudness of the track
FAINT = 35.0  # the same; nobody misses a sound like that after a pause
PAUSE = 2.0  # seconds
PATIENCE = 900.0  # seconds
LOOK = 0.2  # seconds between two looks whether it is still wanted

LEVEL = "lavfi.astats.Overall.RMS_level"
SAMPLES = "lavfi.astats.Overall.Number_of_samples"
VALUE_RE = re.compile(rf"^({re.escape(LEVEL)}|{re.escape(SAMPLES)})=(\S+)$", re.M)
# ffmpeg stops at an error of the disk or the network as at the end of the file, and the
# exit code is 0. In a file that is damaged itself it finds invalid data instead.
UNREAD_RE = re.compile(r"Error during demuxing: (?!Invalid data)|Input/output error")


class NotMeasured(Exception):
    """The message says why."""


@dataclass(frozen=True)
class Silence:
    start: float  # seconds from the beginning of the file
    length: float


@dataclass(frozen=True)
class Levels:
    """Levels are in dB, 0 is full scale, and there are STEPS of them in a second."""

    duration: float  # seconds, exactly
    loudness: float | None = None  # of the loud parts; None: there is no sound at all
    first: float = 0.0  # seconds; before it the file is silent
    last: float = 0.0  # seconds; after it the file is silent
    head: tuple[float, ...] = ()  # the levels from first on
    tail: tuple[float, ...] = ()  # the levels up to last
    silence: Silence | None = None  # the longest between two sounds


def measuring(path: Path) -> list[str]:
    """Write the level and the number of samples of every step to stdout."""
    values = "measure_perchannel=none:measure_overall=RMS_level+Number_of_samples"
    sound = f"aresample={RATE},asetnsamples={RATE // STEPS}:p=0"
    sound += f",astats=metadata=1:reset=1:{values},ametadata=mode=print:file=-"
    command = [*FFMPEG, "-threads", "1", "-i", f"file:{path}", "-map", "0:a:0"]
    return [*command, "-af", sound, "-f", "null", "-"]


def measure(path: Path, wanted: Callable[[], bool] = lambda: True) -> Levels:
    """Raises NotMeasured because of the file, or OSError if it could not be read to its
    end, also because it is no longer wanted."""
    # Playing goes first when the computer is busy.
    command = ["nice", "-n", "10", *measuring(path)]
    code, printed, said = run(command, wanted)
    levels, samples = values(printed)
    if UNREAD_RE.search(said) or not path.is_file():
        raise OSError(said or "the file is gone")
    if code or not samples:
        raise NotMeasured(said.splitlines()[0] if said else "the file has no sound")
    return evaluate(levels, samples / RATE)


def run(command: list[str], wanted: Callable[[], bool]) -> tuple[int, str, str]:
    """The exit code and what was written to stdout and stderr."""
    until = time.monotonic() + PATIENCE
    pipe = subprocess.PIPE
    with subprocess.Popen(command, stdout=pipe, stderr=pipe) as process:
        while True:
            try:
                printed, said = process.communicate(timeout=LOOK)
                break
            except subprocess.TimeoutExpired:
                if wanted() and time.monotonic() < until:
                    continue
                process.kill()
                if not wanted():
                    raise InterruptedError("it is not wanted any more") from None
                raise NotMeasured("reading the file takes too long") from None
    return (
        process.returncode,
        printed.decode(errors="replace"),
        said.decode(errors="replace").strip(),
    )


def values(printed: str) -> tuple[list[float], int]:
    """The levels, and the number of all samples."""
    levels: list[float] = []
    samples = 0
    for name, value in VALUE_RE.findall(printed):
        if name == LEVEL:
            levels.append(float(value))  # also "-inf"
        else:
            samples += int(float(value))
    return levels, samples


def evaluate(levels: Sequence[float], duration: float) -> Levels:
    heard = [i for i, level in enumerate(levels) if level > FLOOR]
    if not heard:
        return Levels(duration)
    loudness = average([levels[i] for i in heard])
    loudness = average([levels[i] for i in heard if levels[i] >= loudness - LOUD])
    first, end = heard[0], heard[-1] + 1
    return Levels(
        duration,
        loudness,
        first / STEPS,
        min(end / STEPS, duration),
        tuple(levels[first : min(first + EDGE, end)]),
        tuple(levels[max(end - EDGE, first) : end]),
        longest_silence(levels, loudness - SILENT),
    )


def average(levels: Sequence[float]) -> float:
    return 10 * math.log10(sum(10 ** (level / 10) for level in levels) / len(levels))


def longest_silence(levels: Sequence[float], limit: float) -> Silence | None:
    heard = [i for i, level in enumerate(levels) if level > limit]
    gaps = [(b - a - 1, a + 1) for a, b in zip(heard, heard[1:], strict=False)]
    length, start = max(gaps, key=lambda gap: gap[0], default=(0, 0))
    return Silence(start / STEPS, length / STEPS) if length else None


def pack(levels: Sequence[float]) -> bytes:
    """One byte for a level, in steps of half a dB down to -127.5."""
    return bytes(round(min(max(-level, 0.0), 127.5) * 2) for level in levels)


def unpack(stored: bytes) -> tuple[float, ...]:
    return tuple(-byte / 2 for byte in stored)


def store(con: sqlite3.Connection, track: sqlite3.Row, levels: Levels) -> None:
    silence = levels.silence or Silence(0.0, 0.0)
    con.execute(
        "INSERT OR REPLACE INTO level VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            *(track["album"], track["id"], track["stamp"], VERSION),
            *(levels.duration, levels.loudness, levels.first, levels.last),
            *(pack(levels.head), pack(levels.tail)),
            *(silence.start, silence.length),
        ],
    )


def stored(row: sqlite3.Row) -> Levels | None:
    """For the rows of stations.track_rows()."""
    if row["first"] is None:
        return None
    levels = Levels(
        row["exact_duration"],
        row["loudness"],
        row["first"],
        row["last"],
        unpack(row["head"]),
        unpack(row["tail"]),
        Silence(row["silence_start"], row["silence"]) if row["silence"] else None,
    )
    return without_rest(levels)


def without_rest(levels: Levels) -> Levels:
    """If there is nothing but a faint noise after the silence, such as a click at the end
    of the file, the track ends before the silence."""
    silence, tail = levels.silence, levels.tail
    if levels.loudness is None or silence is None or silence.length < PAUSE:
        return levels
    end = math.ceil(levels.last * STEPS - 1e-6)
    rest = end - round((silence.start + silence.length) * STEPS)
    if rest > len(tail) or max(tail[-rest:]) > levels.loudness - FAINT:
        return levels
    kept = max(len(tail) - rest - round(silence.length * STEPS), 0)
    return replace(levels, last=silence.start, tail=tail[:kept], silence=None)
