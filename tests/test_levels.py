import math
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from cortege.levels import (
    EDGE,
    FLOOR,
    LEVEL,
    SAMPLES,
    Levels,
    NotMeasured,
    Silence,
    evaluate,
    measure,
    pack,
    unpack,
    without_rest,
)

NOTHING = -math.inf
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def test_silence_around_the_sound_is_left_out() -> None:
    found = evaluate([NOTHING, -80.0, *[-12.0] * 50, -30.0, *[NOTHING] * 20], 7.25)
    assert (found.first, found.last) == (0.2, 5.3)
    assert found.head == found.tail == (*[-12.0] * 50, -30.0)
    assert found.silence is None
    assert found.duration == 7.25


def test_quiet_parts_do_not_count_for_the_loudness() -> None:
    found = evaluate([-40.0] * 500 + [-10.0] * 100, 60.0)
    assert found.loudness == pytest.approx(-10.0)


def test_only_the_edges_are_kept() -> None:
    levels = [-10.0 - i / 100 for i in range(1000)]
    found = evaluate(levels, 100.0)
    assert found.head == tuple(levels[:EDGE])
    assert found.tail == tuple(levels[-EDGE:])


def test_longest_silence() -> None:
    sound = [-12.0] * 30
    found = evaluate(
        [*sound, *[-60.0] * 5, *sound, *[FLOOR - 1] * 80, *sound, *[NOTHING] * 200], 37.5
    )
    assert found.silence == Silence(6.5, 8.0)


def test_file_without_sound() -> None:
    found = evaluate([NOTHING] * 30, 3.0)
    assert found.loudness is None
    assert found.head == found.tail == ()


def test_stored_levels() -> None:
    assert unpack(pack([0.4, 0.0, -12.3, -69.9, NOTHING])) == (0, 0, -12.5, -70, -127.5)


@needs_ffmpeg
@pytest.mark.parametrize(("rate", "channels"), [(44100, 2), (48000, 1), (96000, 2)])
def test_measuring(tmp_path: Path, rate: int, channels: int) -> None:
    """A second of silence, two of sound, half a second of silence."""

    def level(i: int) -> int:
        return 8192 if rate <= i < 3 * rate and i // 50 % 2 else 0

    raw = b"".join(struct.pack("<h", level(i)) * channels for i in range(7 * rate // 2))
    path = tmp_path / "a % 'strange' name.flac"
    command = ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate)]
    command += ["-ac", str(channels), "-i", "pipe:0", f"file:{path}"]
    subprocess.run(command, input=raw, check=True)
    found = measure(path)
    assert found.duration == pytest.approx(3.5, abs=0.0001)
    assert (found.first, found.last) == (pytest.approx(1.0), pytest.approx(3.0, abs=0.11))
    assert found.loudness == pytest.approx(-15.05, abs=0.3)


def ending(pause: float, rest: float, level: float) -> Levels:
    """A minute of music, a fade of 4 seconds, a pause and a rest."""
    fade = [-10.0 - i for i in range(40)]
    after = [NOTHING] * round(pause * 10) + [level] * round(rest * 10)
    levels = [-10.0] * 600 + fade + after
    return evaluate(levels, len(levels) / 10)


@pytest.mark.parametrize("pause", [3.0, 10.0, 200.0])
def test_click_after_the_end_is_not_a_part_of_the_track(pause: float) -> None:
    found = ending(pause, 0.3, -52)
    assert found.silence == Silence(64.0, pause)
    cut = without_rest(found)
    assert (cut.last, cut.silence, cut.duration) == (64.0, None, found.duration)
    whole = ending(0, 0, 0)
    assert cut.tail == whole.tail[len(whole.tail) - len(cut.tail) :]
    assert len(cut.tail) == max(300 - round(pause * 10) - 3, 0)


def test_what_is_heard_after_a_silence_is_a_part_of_the_track() -> None:
    for levels in (
        ending(10, 0.5, -10),  # a last chord
        ending(10, 20, -36),  # a quiet hidden track
        ending(10, 40, -52),  # too long to know all of it
        ending(1, 0.3, -52),  # only a dip while it fades away
        ending(0, 0, 0),
        evaluate([NOTHING] * 5, 0.5),
    ):
        assert without_rest(levels) == levels


@pytest.mark.parametrize(
    ("said", "code", "error"),
    [
        ("[in#0] Error during demuxing: Input/output error", 0, OSError),
        ("[in#0] Error during demuxing: Stale file handle", 0, OSError),
        ("x.flac: Input/output error", 1, OSError),
        ("x.flac: Invalid data found when processing input", 1, NotMeasured),
        ("[in#0] Error during demuxing: Invalid data found", 0, None),
        ("[mp3] Header missing", 0, None),
    ],
)
def test_file_that_was_not_read_to_its_end(
    said: str,
    code: int,
    error: type[Exception] | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "x.flac"
    path.touch()
    script = (
        f"echo '{LEVEL}=-12.0'; echo '{SAMPLES}=4410'; echo '{said}' >&2; exit {code}"
    )
    monkeypatch.setattr("cortege.levels.measuring", lambda _: ["sh", "-c", script])
    if error:
        with pytest.raises(error):
            measure(path)
    else:
        assert measure(path).duration == pytest.approx(0.1)
