"""Trying out whether the installed ffmpeg can do what cortege needs.

The number of the version does not tell: builds from the source often have none, and every
encoder can be left out when ffmpeg is built. So a second of sound goes through the same
commands that the channels use.
"""

import re
import struct
import subprocess
import tempfile
from pathlib import Path

from .clips import LOUDNESS_RE, PEAK_RE, conversion
from .levels import STEPS, measuring, values
from .listen import header
from .pcm import RATE, SECOND
from .sender import decoding, hls_encoding, mp3_encoding

PATIENCE = 30.0  # seconds
FIRST = 7  # number of the first segment, to see that it is used
ERROR_RE = re.compile(r"error|unknown|unrecognized|invalid|not found|no such", re.I)
SOURCE_RE = re.compile(r"^\[[^]]*\] *")  # the part of ffmpeg that writes a line


class Unable(Exception):
    """What ffmpeg says about it."""


def problems() -> list[str]:
    """What this ffmpeg cannot do, a sentence for each. Raises FileNotFoundError if there
    is none."""
    found: list[str] = []
    with tempfile.TemporaryDirectory(prefix="cortege-") as name:
        folder = Path(name)
        trials = {
            "play audio files": decode,
            "make the HLS streams": make_hls,
            "make the MP3 streams": make_mp3,
            "convert inserted files": convert,
            "measure the loudness": measure,
        }
        for purpose, trial in trials.items():
            try:
                trial(folder)
            except Unable as e:
                found.append(f"ffmpeg cannot {purpose}: {e}")
    return found


def decode(folder: Path) -> None:
    pcm = run(decoding(wav(folder), -6.0))[0]
    if abs(len(pcm) - SECOND) > SECOND / 10 or not any(pcm):
        raise Unable("the sound is not complete")


def make_hls(folder: Path) -> None:
    run(hls_encoding(folder, FIRST), tone())
    try:
        playlist = (folder / "index.m3u8").read_text()
    except FileNotFoundError:
        raise Unable("there is no playlist") from None
    parts = (f"init-{FIRST}.mp4", f"{FIRST}.m4s")
    complete = all(part in playlist and (folder / part).is_file() for part in parts)
    if not complete or "#EXT-X-PROGRAM-DATE-TIME:" not in playlist:
        raise Unable("the playlist is not complete")


def make_mp3(_: Path) -> None:
    if not run(mp3_encoding(), tone())[0]:
        raise Unable("there is no sound")


def convert(folder: Path) -> None:
    target = folder / "clip.flac"
    said = run(conversion(wav(folder), target))[1]
    if not target.is_file() or not LOUDNESS_RE.search(said) or not PEAK_RE.search(said):
        raise Unable("the loudness is missing")


def measure(folder: Path) -> None:
    levels, samples = values(run(measuring(wav(folder)))[0].decode(errors="replace"))
    if len(levels) != STEPS or samples != RATE or not all(-20 < x < 0 for x in levels):
        raise Unable("the levels are not complete")


def wav(folder: Path) -> Path:
    path = folder / "tone.wav"
    path.write_bytes(header(SECOND) + tone())
    return path


def tone() -> bytes:
    """A second of a sawtooth wave, as PCM."""
    period = RATE // 441
    wave = (i * 16_000 // period - 8_000 for i in range(period))
    return b"".join(struct.pack("<hh", level, level) for level in wave) * 441


def run(command: list[str], sound: bytes = b"") -> tuple[bytes, str]:
    """Return what the command writes to stdout and stderr. Raises Unable."""
    try:
        done = subprocess.run(command, input=sound, capture_output=True, timeout=PATIENCE)
    except subprocess.TimeoutExpired:
        raise Unable(f"it was not done after {PATIENCE:.0f} seconds") from None
    said = done.stderr.decode(errors="replace")
    if done.returncode:
        raise Unable(reason(said) or f"it ended with code {done.returncode}")
    return done.stdout, said


def reason(said: str) -> str:
    """The first line about an error. Those after it only say what else fails then."""
    lines = [SOURCE_RE.sub("", line).strip() for line in said.splitlines()]
    return next((line for line in lines if ERROR_RE.search(line)), "").rstrip(".")
