"""Audio files that a channel plays once, such as announcements.

A clip is a play like any other, but its track has no album: it is called "/7", with the
number of the clip after the slash. The file is deleted after a day, the name stays for
the history of the channel.
"""

import contextlib
import re
import sqlite3
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from mutagen.asf import ASFTags
from threnody import TagError, open_audio, tags_of

from . import audio

FOLDER = "clips"  # below the data folder
KEPT = 86_400.0  # seconds; a clip waits for the end of one track at most
PATIENCE = 300.0  # seconds
LOUDNESS = -18.0  # LUFS, the level that ReplayGain brings music to
MOST_GAIN = 20.0  # dB, or a recording of silence would become loud noise
# Without this a file could be a list of addresses that ffmpeg would open.
FORMATS = "aac,aiff,asf,flac,matroska,mov,mp3,ogg,wav"

LOUDNESS_RE = re.compile(r"^\s*I:\s+(\S+) LUFS$", re.M)
PEAK_RE = re.compile(r"^\s*Peak:\s+(\S+) dBFS$", re.M)


class ClipError(Exception):
    """The file cannot be played; the message says why."""


@dataclass(frozen=True)
class Clip:
    id: int
    name: str
    duration: float  # seconds
    gain: float  # dB

    @property
    def track(self) -> str:
        return f"/{self.id}"


def is_clip(track: str) -> bool:
    return track.startswith("/")


def path_of(folder: Path, track: str) -> Path:
    return folder / f"{int(track[1:])}.flac"


def add(con: sqlite3.Connection, folder: Path, source: Path, name: str) -> Clip:
    """Convert a file and store it. The name is used if the file has no title."""
    remove_old(folder)
    title = title_of(source) or name
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as made:
        target = Path(made.name)
    try:
        gain = convert(source, target)
        try:
            duration = audio.read(target).stream.duration
        except TagError as e:
            raise ClipError("the file has no sound") from e
        if not duration:
            raise ClipError("the file has no sound")
        cursor = con.execute(
            "INSERT INTO clip (name, duration, gain) VALUES (?, ?, ?)",
            [title, duration, gain],
        )
        assert cursor.lastrowid is not None
        clip = Clip(cursor.lastrowid, title, duration, gain)
        target.replace(path_of(folder, clip.track))
    finally:
        target.unlink(missing_ok=True)
    return clip


def find(con: sqlite3.Connection, track: str) -> Clip | None:
    row = con.execute("SELECT * FROM clip WHERE id = ?", [int(track[1:])]).fetchone()
    return Clip(row["id"], row["name"], row["duration"], row["gain"]) if row else None


def title_of(path: Path) -> str | None:
    try:
        tags: object = open_audio(path).tags
        title = asf_title(tags) if isinstance(tags, ASFTags) else tags_of(tags).title
    except TagError:
        return None
    return (title or "").strip()[:200] or None


def asf_title(tags: ASFTags) -> str:
    """threnody does not know the tags of WMA files."""
    return next((str(value) for value in tags.get("Title") or []), "")


def conversion(source: Path, target: Path) -> list[str]:
    """Write the sound as FLAC and its loudness to stderr."""
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-y"]
    command += ["-format_whitelist", FORMATS, "-i", f"file:{source}", "-map", "0:a:0"]
    command += ["-af", "ebur128=peak=sample:framelog=verbose", "-map_metadata", "-1"]
    return [*command, "-ar", "44100", "-ac", "2", "-f", "flac", f"file:{target}"]


def convert(source: Path, target: Path) -> float:
    """Write the sound as FLAC and return the gain that makes it as loud as the music."""
    try:
        done = subprocess.run(
            conversion(source, target),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=PATIENCE,
        )
    except FileNotFoundError as e:
        raise ClipError("ffmpeg is not installed") from e
    except subprocess.TimeoutExpired as e:
        raise ClipError("reading the file takes too long") from e
    loudness = LOUDNESS_RE.findall(done.stderr)
    peak = PEAK_RE.findall(done.stderr)
    if done.returncode or not loudness or not peak:
        raise ClipError("this is not an audio file that can be played")
    with contextlib.suppress(ValueError):
        gain = min(LOUDNESS - float(loudness[-1]), -float(peak[-1]), MOST_GAIN)
        return round(gain, 2)
    return 0.0


def remove_old(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for path in folder.iterdir():
        with contextlib.suppress(OSError):
            if path.stat().st_mtime < time.time() - KEPT:
                path.unlink()
