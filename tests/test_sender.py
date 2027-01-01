import asyncio
import cmath
import contextlib
import math
import re
import shutil
import sqlite3
import struct
import subprocess
import time
from array import array
from collections.abc import Generator, Iterator
from datetime import datetime
from itertools import islice
from pathlib import Path

import pytest
from conftest import Library, sign_in
from fastapi.testclient import TestClient
from httpx2 import Response
from threnody import open_audio

from cortege import audio, catalog, clips, stations
from cortege.accounts import Role
from cortege.api.sound import Sound
from cortege.levels import measure, store
from cortege.pcm import FRAME, SECOND
from cortege.scan import scan
from cortege.sender import ICY_EVERY, MP3_QUEUE, Listener, Mp3, Source, icy_title, mix
from cortege.service import create_app
from cortege.settings import Settings
from cortege.timeline import Timeline

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def tone(path: Path, seconds: float, *tags: str) -> None:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i"]
    command += [f"sine=440:r=44100:d={seconds}", "-ac", "2"]
    subprocess.run(
        [*command, *(a for t in tags for a in ("-metadata", t)), path], check=True
    )


@pytest.fixture
def radio(library: Library) -> Library:
    folder = library.add("Band/One", "a", ["A", "B", "C"])
    tone(folder / "01 A.flac", 12, "REPLAYGAIN_TRACK_GAIN=-3.50 dB")
    tone(folder / "02 B.flac", 7.5)
    tone(folder / "03 C.flac", 9)
    scan(library.con, library.root, read=audio.read)
    playlist = stations.in_order(["a/1", "a/2", "a/3"])
    id = stations.save_playlist(library.con, "p", playlist)
    stations.add_channel(library.con, "Test", id)
    return library


@pytest.fixture
def client(radio: Library, tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(radio.root, radio.data, tmp_path / "cache", None, False)
    with TestClient(create_app(settings)) as client:
        sign_in(client, radio, "Ada", Role.EDIT)
        yield client


def plays_of(source: Source) -> Timeline:
    assert isinstance(source.plays, Timeline)
    return source.plays


def source(library: Library, missing: list[int]) -> Source:
    timeline = Timeline(stations.channels(library.con)[0])
    timeline.load(library.con, time.time())
    names = {"a/1": "01 A.flac", "a/2": "02 B.flac", "a/3": "03 C.flac"}

    def locate(play: object) -> Path | None:
        path = library.root / "Band/One" / names[getattr(play, "track")]
        return path if path.exists() else None

    return Source(timeline, locate, lambda: missing.append(1))


def test_gain_is_read(radio: Library) -> None:
    row = radio.con.execute("SELECT * FROM track WHERE id = '1'").fetchone()
    assert (row["track_gain"], row["track_peak"], row["duration"]) == (-3.5, None, 12)


@pytest.mark.parametrize("suffix", ["mp3", "m4a"])
def test_gain_is_read_from_other_formats(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"x.{suffix}"
    options = ["-movflags", "use_metadata_tags"] if suffix == "m4a" else []
    tone(path, 1, "REPLAYGAIN_TRACK_GAIN=-3.50 dB")
    if options:
        file = open_audio(path)
        file["----:com.apple.iTunes:replaygain_track_gain"] = b"-3.50 dB"
        file.save()
    assert audio.read(path).gain.track == -3.5


def test_sound_is_continuous(radio: Library) -> None:
    """Starting within a track, the sound goes on exactly to the end of the third."""
    s = source(radio, [])
    first = plays_of(s).around(0, 0, 0)[0]
    sound = b""
    for data in s.pcm(first.start + 5):
        sound += data
        if len(sound) >= (12 - 5 + 7.5 + 9) * SECOND:
            break
    plays = plays_of(s).around(0, 0, 3)
    assert [round(p.start - first.start, 3) for p in plays] == [0, 12, 19.5, 28.5]
    # The tone never stops, so there is no silence longer than a few samples.
    assert bytes(400) not in sound


def test_silence_between_tracks_is_left_out(radio: Library) -> None:
    """The samples are those of the files, without a gap."""
    folder = radio.root / "Band/One"
    for name in ("01 A.flac", "03 C.flac"):
        command = ["ffmpeg", "-v", "error", "-y", "-i", folder / name, "-af"]
        subprocess.run([*command, "adelay=1500:all=1,apad=pad_dur=2", folder / "x.flac"])
        (folder / "x.flac").replace(folder / name)
    scan(radio.con, radio.root, read=audio.read)
    for row in catalog.tracks(radio.con, "a"):
        path = folder / row["file"]
        store(radio.con, row, measure(path))
    playlist = stations.in_order(["a/1", "a/3"])
    stations.save_playlist(radio.con, "p", playlist, replace=True)
    s = source(radio, [])
    first = plays_of(s).around(0, 0, 0)[0]
    sound = b""
    for data in s.pcm(first.start):
        sound += data
        if len(sound) >= (1.5 + 12 + 9) * SECOND:
            break
    starts = [p.start - first.start for p in plays_of(s).around(0, 0, 2)]
    assert starts == [0, pytest.approx(13.5), pytest.approx(22.5)]
    begin = round(1.5 * SECOND) + FRAME
    assert not any(sound[: begin - 5 * FRAME])
    assert bytes(400) not in sound[begin:]


def strength(sound: bytes, frequency: float) -> float:
    """How much of a frequency there is in a sound, 1 for the tones of these tests."""
    left = array("h", sound)[::2]
    turn = 2j * math.pi * frequency / 44100
    found = abs(sum(x * cmath.exp(turn * i) for i, x in enumerate(left)))
    # ffmpeg gives a tone an eighth of full scale, and 3 dB less in stereo.
    return found / len(left) * 2 / 4096 * math.sqrt(2)


@pytest.fixture
def fading(radio: Library) -> Library:
    """A sounds for 6 seconds and is quiet for 4 more, C has another tone."""
    folder = radio.root / "Band/One"
    quiet = "volume=enable='gt(t,6)':volume=0.05"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i"]
    for name, sound in (
        ("01 A", f"sine=441:r=44100:d=10,{quiet}"),
        ("03 C", "sine=882:r=44100:d=9"),
    ):
        path = folder / f"{name}.flac"
        subprocess.run([*command, sound, "-ac", "2", path], check=True)
    scan(radio.con, radio.root, read=audio.read)
    for row in catalog.tracks(radio.con, "a"):
        store(radio.con, row, measure(folder / row["file"]))
    playlist = stations.in_order(["a/1", "a/3"])
    stations.save_playlist(radio.con, "p", playlist, replace=True)
    return radio


def sound_of(source: Source, start: float, seconds: float) -> bytes:
    sound = b""
    with contextlib.closing(source.pcm(start)) as parts:
        while len(sound) < seconds * SECOND:
            sound += next(parts)
    return sound[: round(seconds * SECOND)]


def test_tracks_are_mixed(fading: Library) -> None:
    s = source(fading, [])
    first, second, third = plays_of(s).around(0, 0, 2)
    assert second.start - first.start == pytest.approx(6, abs=0.11)
    assert third.start - second.start == pytest.approx(9)
    sound = sound_of(s, first.start, 16)

    def tones(second: float) -> tuple[float, float]:
        part = sound[round(second * 10) * SECOND // 10 :][: SECOND // 10]
        return strength(part, 441), strength(part, 882)

    # Without ReplayGain the volume is -6 dB.
    assert tones(5) == (pytest.approx(0.5, abs=0.02), pytest.approx(0, abs=0.01))
    assert tones(8) == (pytest.approx(0.025, abs=0.01), pytest.approx(0.5, abs=0.02))
    assert tones(11) == (pytest.approx(0, abs=0.01), pytest.approx(0.5, abs=0.02))
    assert len(plays_of(s).sounding(first.start + 8)) == 2


def test_transition_with_the_blending_of_the_playlist(
    fading: Library, client: TestClient
) -> None:
    def heard(**blend: str) -> bytes:
        params = {"one": "a/1", "two": "a/3", "seconds": 5, **blend}
        return client.get("/api/transition", params=params).content[44:]

    # The change is in the middle, where the second track begins. Its first sound is
    # there, and the first track is only heard after it if they overlap.
    part = slice(5 * SECOND, 5 * SECOND + SECOND // 10)
    assert strength(heard()[part], 441) == pytest.approx(0.025, abs=0.01)
    assert strength(heard(blend="off")[part], 441) == pytest.approx(0, abs=0.01)
    assert heard() == heard(blend="normal")
    refused = {"one": "a/1", "two": "a/3", "blend": "hard"}
    assert client.get("/api/transition", params=refused).status_code == 422


def test_beginning_while_two_tracks_are_heard(fading: Library) -> None:
    s = source(fading, [])
    first = plays_of(s).around(0, 0, 0)[0]
    whole = sound_of(s, first.start, 12)
    assert sound_of(s, first.start + 8, 4) == whole[8 * SECOND :]


def test_file_is_longer_than_it_was_when_measured(fading: Library) -> None:
    path = fading.root / "Band/One/01 A.flac"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i"]
    longer = "sine=441:r=44100:d=25"
    subprocess.run([*command, longer, "-ac", "2", path], check=True)
    s = source(fading, [])
    first, second = plays_of(s).around(0, 0, 1)
    planned = (first.end, second.start)
    for start in (first.start, second.start + 1):
        sound = sound_of(s, start, first.end + 2 - start)
        assert strength(sound[-3 * SECOND :][: SECOND // 10], 441) > 0.1
        assert strength(sound[-SECOND:][: SECOND // 10], 441) < 0.01
    assert (first.end, second.start) == planned


def test_second_track_fails_while_the_first_is_heard(fading: Library) -> None:
    (fading.root / "Band/One/03 C.flac").unlink()
    s = source(fading, [])
    first, second, third = plays_of(s).around(0, 0, 2)
    sound = sound_of(s, first.start, 11)
    assert second.failed and not first.failed
    # What follows does not begin before the first has ended.
    assert third.start == pytest.approx(first.end)
    assert first.end - second.start > 3
    assert strength(sound[7 * SECOND :][: SECOND // 10], 441) > 0.01


def test_mixing_too_loud_sounds() -> None:
    loud = struct.pack("<4h", 30000, -30000, 100, 7)
    assert struct.unpack("<4h", mix(loud, loud)) == (32767, -32768, 200, 14)
    assert struct.unpack("<4h", mix(loud, loud[:4])) == (32767, -32768, 100, 7)
    assert mix(loud, b"") == loud


def test_missing_file_becomes_a_short_silence(radio: Library) -> None:
    missing: list[int] = []
    s = source(radio, missing)
    (radio.root / "Band/One/02 B.flac").unlink()
    first, second, third = plays_of(s).around(0, 0, 2)
    size = 0
    for data in s.pcm(first.start):
        size += len(data)
        if size > 15 * SECOND:
            break
    assert missing and second.failed and not third.failed
    assert third.start == pytest.approx(first.start + 14)


def test_hls(client: TestClient) -> None:
    [channel] = client.get("/api/channels").json()
    assert (channel["id"], channel["now"]["artist"]) == ("test", ["Band"])
    response = client.get(channel["hls"])
    assert response.headers["content-type"] == "application/vnd.apple.mpegurl"
    text = response.text
    times = re.findall(r"DATE-TIME:(.+)", text)
    first = datetime.fromisoformat(times[0]).timestamp()
    assert first == pytest.approx(time.time() - 19, abs=2)
    for name in re.findall(r"^\d+\.m4s$|init-\d+\.mp4", text, re.M):
        assert client.get(f"/live/test/{name}").status_code == 200
    assert client.get("/live/test/index.m3u8.tmp").status_code == 404
    # A second request gets the same stream with the same times.
    assert times[0] in client.get(channel["hls"]).text


@pytest.mark.parametrize("where", ["encoder", "locate"])
def test_stream_goes_on_after_an_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    monkeypatch.setattr("cortege.worker.PAUSE", 0.01)
    station = client.app.state.radio.stations["test"]  # pyright: ignore
    errors = {
        "encoder": OSError("too many open files"),
        "locate": sqlite3.OperationalError("unable to open database file"),
    }
    owner = station.hls if where == "encoder" else station.hls.source
    works = getattr(owner, where)

    def fails_once(*values: object) -> object:
        if error := errors.pop(where, None):
            raise error
        return works(*values)

    monkeypatch.setattr(owner, where, fails_once)
    assert client.get("/live/test/index.m3u8").status_code == 200
    assert where not in errors


def test_transition(client: TestClient, radio: Library) -> None:
    def get(one: str, two: str, seconds: float = 5) -> Response:
        params = {"one": one, "two": two, "seconds": seconds}
        return client.get("/api/transition", params=params)

    # The same samples as in the channel, 5 s before and after the change.
    s = source(radio, [])
    start = plays_of(s).around(0, 0, 0)[0].start
    change = 12 * SECOND
    whole = b""
    for data in s.pcm(start):
        whole += data
        if len(whole) > change + 5 * SECOND:
            break
    response = get("a/1", "a/2")
    assert response.headers["content-type"] == "audio/wav"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.content[44:] == whole[change - 5 * SECOND : change + 5 * SECOND]
    # A track that is shorter than that is heard from its start.
    assert len(get("a/2", "a/3", 8).content) == 44 + round(15.5 * SECOND)
    assert get("a/1", "a/9").status_code == 404
    assert get("a/1", "a/2", 0).status_code == 422


def test_listening_to_a_track(client: TestClient, tmp_path: Path) -> None:
    address = "/api/albums/a/tracks/1/audio"

    def part(range: str) -> Response:
        return client.get(address, headers={"Range": range})

    whole = client.get(address).content
    (tmp_path / "x.wav").write_bytes(whole)
    assert audio.read(tmp_path / "x.wav").stream.duration == pytest.approx(12)
    # Any part is the same as in the whole, also from the middle of a sample.
    for first, last in ((0, 1), (0, 43), (40, 60), (44, 99), (700_003, 700_900)):
        response = part(f"bytes={first}-{last}")
        assert (response.status_code, response.content) == (206, whole[first : last + 1])
        assert response.headers["content-range"] == f"bytes {first}-{last}/{len(whole)}"
    assert part("bytes=2000000-").content == whole[2_000_000:]
    assert part("bytes=-10").content == whole[-10:]
    assert part(f"bytes={len(whole)}-").status_code == 416
    assert part("bytes=-").content == whole
    assert client.get("/api/albums/a/tracks/9/audio").status_code == 404


def test_listening_to_a_damaged_or_shorter_file(
    client: TestClient, radio: Library
) -> None:
    folder = radio.root / "Band/One"
    (folder / "01 A.flac").write_bytes(b"no sound")
    tone(folder / "02 B.flac", 5)
    assert client.get("/api/albums/a/tracks/1/audio").status_code == 404
    sound = client.get("/api/albums/a/tracks/2/audio").content
    assert len(sound) == 44 + round(7.5 * SECOND)
    assert not any(sound[-2 * SECOND :]) and any(sound[4 * SECOND : 5 * SECOND])


def test_the_decoder_stops_when_the_browser_leaves() -> None:
    closed: list[bool] = []

    def data() -> Generator[bytes]:
        try:
            while True:
                yield b"sound"
        finally:
            closed.append(True)

    async def receive() -> dict[str, str]:
        return {"type": "http.disconnect"}

    async def send(_: object) -> None:
        await asyncio.sleep(0)

    response = Sound(data(), 200, {})
    asyncio.run(response({"type": "http"}, receive, send))
    assert closed


def mp3_of(radio: Library) -> Mp3:
    return Mp3(source(radio, []))


def test_mp3_ends_when_the_channel_is_switched_off(radio: Library) -> None:
    stream = mp3_of(radio)

    async def listen() -> tuple[list[float], list[float]]:
        sound = stream.listen()
        heard = [(await anext(sound))[0]]
        await asyncio.to_thread(stream.stop)
        heard += [moment async for moment, _ in sound]
        # This one asked for the stream while the channel was being switched off.
        return heard, [moment async for moment, _ in stream.listen()]

    heard, late = asyncio.run(asyncio.wait_for(listen(), 10))
    assert heard[0] == pytest.approx(time.time() - 8, abs=3)
    assert heard == sorted(heard)
    assert late == []
    assert not stream.listeners and not stream.running


def test_mp3_with_titles(radio: Library) -> None:
    stream = mp3_of(radio)

    async def listen() -> bytes:
        data = b""
        async with contextlib.aclosing(stream.with_titles()) as sound:
            async for part in sound:
                data += part
                if len(data) > 3 * ICY_EVERY:
                    break
        await asyncio.to_thread(stream.stop)
        return data

    data = asyncio.run(asyncio.wait_for(listen(), 10))
    length = data[ICY_EVERY] * 16
    title = data[ICY_EVERY + 1 :][:length].rstrip(b"\0").decode()
    assert re.fullmatch(r"StreamTitle='Band - [ABC]';", title)
    # The same title is not sent again, only that there is no new one.
    assert data[2 * ICY_EVERY + 1 + length] == 0


def test_slow_mp3_listener_is_dropped() -> None:
    async def listen() -> list[tuple[float, bytes] | None]:
        listener = Listener()
        for i in range(MP3_QUEUE + 10):
            listener.offer(float(i), b"x")
        return [listener.queue.get_nowait() for _ in range(listener.queue.qsize())]

    *sent, last = asyncio.run(listen())
    assert last is None
    assert len(sent) == MP3_QUEUE + 1


def test_hls_with_a_token(client: TestClient) -> None:
    token = client.post("/api/account/tokens", json={"name": "VLC"}).json()["secret"]
    client.post("/api/logout")
    text = client.get("/live/test/index.m3u8", params={"token": token}).text
    files = re.findall(r"^\d+\.m4s.*$|init-\d+\.mp4[^\"]*", text, re.M)
    assert len(files) > 2
    for name in files:
        assert client.get(f"/live/test/{name}").status_code == 200, name
        plain = name.partition("?")[0]
        assert client.get(f"/live/test/{plain}").status_code == 401


def test_plays_say_whether_the_file_is_missing(
    client: TestClient, radio: Library
) -> None:
    radio.con.execute("UPDATE track SET missing = 1 WHERE title = 'B'")
    plays = client.get("/api/channels/test/program").json()["plays"]
    assert {(p["title"], p["missing"]) for p in plays} >= {("A", False), ("B", True)}


def test_listeners(client: TestClient) -> None:
    address = "/api/channels/test/listeners/12345678-abcd"
    assert client.put(address).status_code == 204
    assert client.get("/api/channels/test").json()["listeners"] == 1
    client.delete(address)
    assert client.get("/api/channels/test").json()["listeners"] == 0
    assert client.put("/api/channels/test/listeners/x").status_code == 422
    assert client.put("/api/channels/none/listeners/12345678").status_code == 404


def test_the_stream_is_over_for_a_listener_who_has_left(client: TestClient) -> None:
    def playlist(listener: str) -> str:
        return client.get("/live/test/index.m3u8", params={"listener": listener}).text

    one, other = "12345678-one", "12345678-other"
    assert "#EXT-X-ENDLIST" not in playlist(one)
    client.delete(f"/api/channels/test/listeners/{one}")
    text = playlist(one)
    assert text.endswith("#EXT-X-ENDLIST\n") and text.count("#EXTINF") >= 3
    assert "#EXT-X-ENDLIST" not in playlist(other)


def test_icy_title() -> None:
    block = icy_title("Band - It's")
    assert len(block) == block[0] * 16 + 1
    assert block[1:].rstrip(b"\0") == b"StreamTitle='Band - It's';"
    assert b"';" not in icy_title("a';b")[1:].rstrip(b"\0")[:-2]


def test_only_the_program_tells_what_comes_next(client: TestClient) -> None:
    heard = client.get("/api/channels/test").json()
    assert heard["plays"] and all(p["start"] <= heard["time"] for p in heard["plays"])
    program = client.get("/api/channels/test/program").json()
    assert any(p["start"] > program["time"] for p in program["plays"])


@pytest.mark.parametrize("error", [struct.error("too short"), IndexError("damaged")])
def test_title_of_a_damaged_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def damaged(*_: object, **__: object) -> None:
        raise error

    monkeypatch.setattr("mutagen.File", damaged)
    assert clips.title_of(tmp_path / "x.ogg") is None


def test_clip(client: TestClient, radio: Library, tmp_path: Path) -> None:
    address = "/api/channels/test/clips"
    binary = {"content-type": "application/octet-stream"}

    def send(data: bytes, name: str) -> Response:
        params = {"name": name}
        return client.post(address, params=params, content=data, headers=binary)

    tone(tmp_path / "x.wav", 3)
    tone(tmp_path / "y.mp3", 2, "title=The news")
    first = send((tmp_path / "x.wav").read_bytes(), "Hello").json()
    second = send((tmp_path / "y.mp3").read_bytes(), "y").json()
    assert (first["title"], first["clip"], first["artist"]) == ("Hello", True, [])
    assert first["duration"] == pytest.approx(3)
    assert second["title"] == "The news"
    # The tone of ffmpeg has about -21 LUFS.
    assert first["track_gain"] == pytest.approx(3, abs=1.5)
    plays = client.get("/api/channels/test/program").json()["plays"]
    assert [p["title"] for p in plays if p["clip"]] == ["Hello", "The news"]

    # threnody does not know this format.
    tone(tmp_path / "z.wma", 1, "title=Old news")
    assert send((tmp_path / "z.wma").read_bytes(), "z").json()["title"] == "Old news"

    # The stream finds the file.
    station = getattr(client.app, "state").radio.stations["test"]
    source: Source = station.mp3.source
    size = sum(len(d) for d in islice(source.pcm(first["start"]), 10))
    assert size > SECOND

    assert client.delete(f"{address}/{second['id']}").status_code == 204
    assert client.delete(f"{address}/{second['id']}").status_code == 409
    assert send(b"#EXTM3U\n#EXTINF:1,\n/etc/passwd\n", "x").status_code == 422
    assert client.post(address, params={"name": "x"}, content=b"x").status_code == 415
    left = {p.suffix for p in (radio.data / "clips").iterdir()}
    assert left == {".flac"}
