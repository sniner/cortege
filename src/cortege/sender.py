"""The streams of a channel.

Every track is decoded to PCM by an ffmpeg of its own, and one encoder per stream turns
the continuous PCM into AAC or MP3. The change from one track to the next happens in the
PCM. A stream only runs while somebody listens to it; it begins a little in the past, so
that a player gets the sound it wants in reserve at once.
"""

import asyncio
import contextlib
import itertools
import logging
import operator
import os
import re
import select
import shutil
import subprocess
import threading
import time
from array import array
from collections import deque
from collections.abc import AsyncGenerator, Callable, Generator, Iterator
from datetime import datetime
from pathlib import Path
from typing import IO

from .pcm import FFMPEG, FRAME, RATE, SECOND
from .timeline import ROUNDED, Play, Plays
from .worker import Worker

log = logging.getLogger(__name__)

CHUNK = SECOND // 5
PART = CHUNK // FRAME  # frames that are passed on at a time
AHEAD = 2.0  # seconds decoded ahead of the clock
STUCK = 15.0  # seconds without data after which a file is given up
FAILED = 2.0  # seconds of silence at least instead of a track that cannot be played
AGAIN = 1.0  # seconds until an encoder that has ended is started again
PCM = ["-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "pipe:0"]

SEGMENT = 6  # seconds
SEGMENTS = 10  # in the playlist
START_SEGMENTS = 3  # players want to have this many before they begin
HLS_BACKLOG = SEGMENT * START_SEGMENTS + 1.0
HLS_IDLE = 60.0  # seconds without a request after which the stream stops
MP3_RATE = 192_000 // 8  # bytes per second
MP3_BACKLOG = 8.0  # what a new listener gets at once, his reserve against dropouts
MP3_IDLE = 15.0
MP3_QUEUE = 500  # chunks a slow listener may be behind before he is dropped
ICY_EVERY = 16_000  # bytes between two titles in the MP3 stream

SEQUENCE_RE = re.compile(r"^#EXT-X-MEDIA-SEQUENCE:(\d+)$", re.M)
TIME_RE = re.compile(r"^#EXT-X-PROGRAM-DATE-TIME:(.+)$", re.M)

Locate = Callable[[Play], Path | None]


# The commands are functions of their own, because ffmpeg.py tries them out at the start.


def decoding(path: Path, gain: float, offset: float = 0.0) -> list[str]:
    seek = ["-ss", f"{offset:.6f}"] if offset else []
    sound = f"volume={gain:.2f}dB,aresample={RATE}"
    command = [*FFMPEG, *seek, "-i", f"file:{path}", "-map", "0:a:0", "-af", sound]
    return [*command, "-f", "s16le", "-ac", "2", "pipe:1"]


def hls_encoding(folder: Path, first: int) -> list[str]:
    """PCM from stdin to files in the folder; first is the number of the first one."""
    command = [*FFMPEG, *PCM, "-c:a", "aac", "-b:a", "256k", "-f", "hls"]
    command += ["-hls_time", str(SEGMENT), "-hls_list_size", str(SEGMENTS)]
    command += ["-start_number", str(first), "-hls_segment_type", "fmp4"]
    command += ["-hls_fmp4_init_filename", f"init-{first}.mp4", "-hls_flags"]
    command += ["delete_segments+program_date_time+omit_endlist+temp_file"]
    command += ["-hls_segment_filename", str(folder / "%d.m4s")]
    return [*command, str(folder / "index.m3u8")]


def mp3_encoding() -> list[str]:
    command = [*FFMPEG, *PCM, "-c:a", "libmp3lame", "-b:a", "192k"]
    command += ["-write_xing", "0", "-id3v2_version", "0", "-flush_packets", "1"]
    return [*command, "-f", "mp3", "pipe:1"]


class Voice:
    """The sound of one play. Places in it are counted in frames."""

    def __init__(self, play: Play, begin: int, sound: Generator[bytes]) -> None:
        self.play = play
        self.begin = begin
        self.place = begin
        self.finished = False
        self.followed = False  # whether the next one has begun, which settles the end
        self._sound = sound
        self._rest = b""

    def take(self, frames: int) -> bytes:
        """The next part of the sound. It is only shorter if the sound ends with it."""
        if (self.play.cut or self.followed) and not self.finished:
            # That can still change while the track is playing.
            frames = min(frames, max(round(self.play.duration * RATE) - self.place, 0))
        while len(self._rest) < frames * FRAME and (more := next(self._sound, b"")):
            self._rest += more
        data, self._rest = self._rest[: frames * FRAME], self._rest[frames * FRAME :]
        self.place += len(data) // FRAME
        return data

    @property
    def failed(self) -> bool:
        """Whether there was too little of it for a file that is all right."""
        wanted = self.play.duration - self.begin / RATE
        return (self.place - self.begin) / RATE < min(1.0, wanted / 2)

    def finish(self, silence: float) -> None:
        """Stop reading. What still comes are these seconds of silence."""
        self.finished = True
        self._sound.close()
        self._rest = bytes(round(silence * RATE) * FRAME)

    def close(self) -> None:
        self._sound.close()


class Source:
    """The sound of some plays as PCM, from a moment on."""

    def __init__(self, plays: Plays, locate: Locate, missing: Callable[[], None]) -> None:
        self.plays = plays
        self.locate = locate
        self.missing = missing  # called when a file is not there

    def pcm(self, start: float) -> Generator[bytes]:
        voices = self._voices(start)
        try:
            while voices:
                newest = voices[-1]
                left = self._until_next(newest)
                if left == 0:
                    if not self._add_next(voices):
                        return
                    continue
                frames = min(left or PART, PART)
                data = newest.take(frames)
                there = len(data) // FRAME
                for voice in voices[:-1]:
                    sound = voice.take(there)
                    data = mix(data, sound)
                    if len(sound) < len(data):
                        self._finish(voice)
                        voices.remove(voice)
                if data:
                    yield data
                if there == frames:
                    continue
                # A track that has failed goes on with silence, and ends the next time.
                if newest.finished or not self._finish(newest):
                    if not self._add_next(voices):
                        return
                    voices.remove(newest)
        finally:
            for voice in voices:
                voice.close()

    def _voices(self, start: float) -> list[Voice]:
        """What is heard at this moment, or else the first play after it."""
        plays = self.plays.sounding(start)
        if not plays:
            return [self._voice(play, 0)] if (play := self.plays.at(start)) else []
        first = plays[0].start
        place = round((start - first) * RATE)
        voices = [
            self._voice(p, max(place - round((p.start - first) * RATE), 0)) for p in plays
        ]
        for voice in voices[:-1]:
            voice.followed = True
        return voices

    def _voice(self, play: Play, begin: int) -> Voice:
        return Voice(play, begin, self._decode(play, begin / RATE))

    def _until_next(self, voice: Voice) -> int | None:
        """The frames until the next play begins, None if it does so when this one ends."""
        play = voice.play
        following = self.plays.after(play, time.time())
        if following is None or following.start > play.end - ROUNDED:
            return None
        return max(round((following.start - play.start) * RATE) - voice.place, 0)

    def _add_next(self, voices: list[Voice]) -> bool:
        play = self.plays.after(voices[-1].play, time.time())
        if play:
            voices[-1].followed = True
            voices.append(self._voice(play, 0))
        return play is not None

    def _finish(self, voice: Voice) -> bool:
        """Tell the timeline how long the play was. Return whether it has failed."""
        failed = voice.failed
        if failed:
            log.warning("%s: %s cannot be played", self.plays.name, voice.play.label)
        seconds = voice.place / RATE + (FAILED if failed else 0.0)
        self.plays.finished(voice.play, seconds, failed=failed)
        voice.finish(voice.play.duration - voice.place / RATE if failed else 0.0)
        return failed

    def _decode(self, play: Play, offset: float) -> Generator[bytes]:
        if (path := self.locate(play)) is None:
            self.missing()
            return
        command = decoding(path, play.gain, play.skip + offset)
        process = subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=0)
        assert process.stdout
        try:
            yield from whole_frames(process.stdout)
        finally:
            process.kill()
            process.wait()
            # Not before it has ended, or it complains about a broken pipe.
            process.stdout.close()


def mix(one: bytes, two: bytes) -> bytes:
    """Both at the same time. The result is as long as the first, two may be shorter."""
    if not two:
        return one
    a, b = array("h", one), array("h", two)
    both = list(map(operator.add, a, itertools.chain(b, itertools.repeat(0))))
    if max(both) > 32767 or min(both) < -32768:
        both = [max(-32768, min(32767, x)) for x in both]
    return array("h", both).tobytes()


def whole_frames(pipe: IO[bytes]) -> Iterator[bytes]:
    """Read a pipe to its end. A read may end within a frame, which would swap the
    channels in the rest of the stream."""
    rest = b""
    while select.select([pipe], [], [], STUCK)[0]:
        if not (data := os.read(pipe.fileno(), CHUNK)):
            return
        data = rest + data
        end = len(data) - len(data) % FRAME
        rest = data[end:]
        if end:
            yield data[:end]
    log.warning("a file delivers no data, it is skipped")


class Stream:
    """An encoder that runs in a thread of its own as long as it is wanted."""

    def __init__(self, source: Source, backlog: float) -> None:
        self.source = source
        self.name = source.plays.name
        self.start = 0.0  # moment of the timeline at which the stream begins
        self._backlog = backlog
        self._worker = Worker(f"stream {self.name}", self._work, self.wanted)

    @property
    def running(self) -> bool:
        return self._worker.running

    def wanted(self) -> bool:
        raise NotImplementedError

    def encoder(self) -> subprocess.Popen[bytes]:
        raise NotImplementedError

    def wake(self) -> None:
        self._worker.start()

    def stop(self) -> None:
        self._worker.stop()

    def _work(self) -> None:
        self._encode()
        # The encoder has ended although somebody listens: begin again.
        if self.wanted():
            self._worker.pause(AGAIN)

    def _encode(self) -> None:
        self.start = time.time() - self._backlog
        process = self.encoder()
        assert process.stdin
        written = 0
        sound = self.source.pcm(self.start)
        try:
            for data in sound:
                process.stdin.write(data)
                process.stdin.flush()
                written += len(data)
                early = self.start + written / SECOND - AHEAD - time.time()
                if early > 0:
                    time.sleep(early)
                if self._worker.stopping or not self.wanted():
                    break
        except OSError as e:
            log.error("%s: the encoder has ended: %s", self.name, e)
        finally:
            sound.close()
            process.kill()
            with contextlib.suppress(OSError):
                process.stdin.close()
            process.wait()
            self.ended()

    def ended(self) -> None:
        pass


class Hls(Stream):
    """AAC in short files. ffmpeg writes the playlist; the times in it are replaced by
    those of the timeline, so that a player can tell which track it is playing."""

    def __init__(self, source: Source, folder: Path) -> None:
        super().__init__(source, HLS_BACKLOG)
        self.folder = folder
        self._asked = 0.0
        self._first = 0  # number of the first segment
        self._shift: float | None = None

    def wanted(self) -> bool:
        return time.time() - self._asked < HLS_IDLE

    def encoder(self) -> subprocess.Popen[bytes]:
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir(parents=True)
        self._shift = None
        # Numbers taken from the time go on after a break, as players demand.
        self._first = int(self.start // SEGMENT)
        command = hls_encoding(self.folder, self._first)
        return subprocess.Popen(command, stdin=subprocess.PIPE)

    def ended(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    async def playlist(self, patience: float = 10.0) -> str | None:
        """Return the playlist, starting the stream if necessary, or None if there is
        nothing to play."""
        self._asked = time.time()
        self.wake()
        until = time.monotonic() + patience
        while time.monotonic() < until:
            if (text := self._read()) and text.count("#EXTINF") >= START_SEGMENTS:
                return self._timed(text)
            await asyncio.sleep(0.05)
        return None

    def ending(self) -> str | None:
        """Return the playlist as it is now, but as that of a stream that is over, or None
        if the stream does not run. Players do not ask again after that."""
        if (text := self._read()) is None:
            return None
        return f"{self._timed(text).rstrip()}\n#EXT-X-ENDLIST\n"

    def _read(self) -> str | None:
        try:
            return (self.folder / "index.m3u8").read_text()
        except FileNotFoundError:
            return None

    def _timed(self, text: str) -> str:
        sequence = SEQUENCE_RE.search(text)
        first = TIME_RE.search(text)
        if sequence is None or first is None:
            return text
        shift = self._shift
        if shift is None:
            # The time of the first segment is known. ffmpeg counts on from there by the
            # length of the segments, so the difference stays the same.
            missed = (int(sequence[1]) - self._first) * SEGMENT
            shift = self.start + missed - datetime.fromisoformat(first[1]).timestamp()
            self._shift = shift

        def corrected(found: re.Match[str]) -> str:
            moment = datetime.fromisoformat(found[1]).timestamp() + shift
            text = (
                datetime.fromtimestamp(moment)
                .astimezone()
                .isoformat(timespec="milliseconds")
            )
            return f"#EXT-X-PROGRAM-DATE-TIME:{text}"

        # After a break the time stamps begin at zero again; a new discontinuity
        # number tells a player that was paused.
        mark = f"{sequence[0]}\n#EXT-X-DISCONTINUITY-SEQUENCE:{self._first}"
        return TIME_RE.sub(corrected, text).replace(sequence[0], mark, 1)

    def file(self, name: str) -> Path | None:
        """The path of a segment, or None if there is none of that name."""
        if not re.fullmatch(r"\d+\.m4s|init-\d+\.mp4", name):
            return None
        path = self.folder / name
        return path if path.is_file() else None


def with_token(playlist: str, token: str) -> str:
    """Players take the addresses of the files from the playlist as they are, without
    the token in the address of the playlist itself."""
    query = f"?token={token}"
    files = re.sub(r"^(?!#)(\S+)$", rf"\g<1>{query}", playlist, flags=re.MULTILINE)
    return re.sub(r'URI="([^"]+)"', rf'URI="\g<1>{query}"', files)


class Listener:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        # Chunks with their moment in the timeline; None: dropped.
        self.queue: asyncio.Queue[tuple[float, bytes] | None] = asyncio.Queue()
        self.lost = False

    def offer(self, moment: float, data: bytes) -> None:
        """Called in the event loop."""
        if self.lost:
            return
        if self.queue.qsize() > MP3_QUEUE:
            self.drop()
        else:
            self.queue.put_nowait((moment, data))

    def drop(self) -> None:
        """Let the stream end after what is in the queue. Called in the event loop."""
        if not self.lost:
            self.lost = True
            self.queue.put_nowait(None)


class Mp3(Stream):
    """One endless MP3 file for every listener."""

    def __init__(self, source: Source) -> None:
        super().__init__(source, MP3_BACKLOG)
        self._lock = threading.Lock()  # for the listeners and what is sent to them
        self.listeners: set[Listener] = set()
        self._recent: deque[tuple[float, bytes]] = deque()
        self._left = 0.0  # when the last listener left

    def wanted(self) -> bool:
        return bool(self.listeners) or time.time() - self._left < MP3_IDLE

    def encoder(self) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            mp3_encoding(), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        assert process.stdout
        threading.Thread(
            target=self._spread, args=(process.stdout, self.start), daemon=True
        ).start()
        return process

    def _spread(self, pipe: IO[bytes], start: float) -> None:
        sent = 0
        with pipe:
            while data := os.read(pipe.fileno(), 8192):
                moment = start + sent / MP3_RATE
                sent += len(data)
                with self._lock:
                    self._recent.append((moment, data))
                    while moment - self._recent[0][0] > MP3_BACKLOG:
                        self._recent.popleft()
                    listeners = list(self.listeners)
                for listener in listeners:
                    with contextlib.suppress(RuntimeError):  # the loop has ended
                        listener.loop.call_soon_threadsafe(listener.offer, moment, data)

    def ended(self) -> None:
        with self._lock:
            self._recent.clear()

    def stop(self) -> None:
        """Also let the listeners go. Their players would wait for more sound."""
        super().stop()
        with self._lock:
            listeners = list(self.listeners)
        for listener in listeners:
            with contextlib.suppress(RuntimeError):  # the loop has ended
                listener.loop.call_soon_threadsafe(listener.drop)

    async def listen(self) -> AsyncGenerator[tuple[float, bytes]]:
        """The stream in chunks, each with its moment in the timeline."""
        listener = Listener()
        with self._lock:
            for moment, data in self._recent:
                listener.offer(moment, data)
            self.listeners.add(listener)
        self.wake()
        if self._worker.stopping:  # stop() may not have seen this listener
            listener.drop()
        try:
            while chunk := await listener.queue.get():
                yield chunk
        finally:
            with self._lock:
                self.listeners.discard(listener)
                self._left = time.time()

    async def with_titles(self) -> AsyncGenerator[bytes]:
        """The stream with the title in it every ICY_EVERY bytes, as players such as
        VLC want it when they send Icy-MetaData: 1."""
        shown: str | None = None
        room = ICY_EVERY
        async with contextlib.aclosing(self.listen()) as chunks:
            async for moment, data in chunks:
                while len(data) >= room:
                    play = self.source.plays.at(moment)
                    title = play.label if play else ""
                    yield data[:room] + (icy_title(title) if title != shown else b"\0")
                    shown = title
                    data = data[room:]
                    room = ICY_EVERY
                if data:
                    yield data
                    room -= len(data)


def icy_title(title: str) -> bytes:
    """A block of metadata: its length divided by 16 in one byte, then the text."""
    # The format has no way to write an apostrophe before a semicolon.
    text = f"StreamTitle='{title.replace("';", '’;')}';".encode()
    if len(text) > 255 * 16:
        text = b"StreamTitle='';"
    blocks = -(-len(text) // 16)
    return bytes([blocks]) + text.ljust(blocks * 16, b"\0")
