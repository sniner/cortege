from dataclasses import replace

import pytest

from cortege.levels import EDGE, Levels, evaluate
from cortege.segue import Append, Blend, Blending, Joint, Piece, choose

LOUD = -12.0


def piece(*parts: tuple[float, float], album: str = "", position: int = 0) -> Piece:
    """A track of parts, each with its seconds and its level."""
    levels = [level for seconds, level in parts for _ in range(round(seconds * 10))]
    length = len(levels) / 10
    return Piece(length, album, position, evaluate(levels, length))


SONG = piece((2, -100), (60, LOUD), (4, -100))


def test_silence_is_left_out() -> None:
    joint = Blend().join(SONG, SONG)
    assert (joint.end, joint.begin) == (62, 2)


def test_what_cannot_be_heard_is_silence_too() -> None:
    """Noise that is above the floor, but far below the music."""
    noisy = piece((2, -65), (60, LOUD), (4, -60))
    assert Blend().join(noisy, noisy) == Joint(62, 2)


def test_quiet_music_is_kept() -> None:
    soft = piece((5, -45), (60, LOUD), (8, -50))
    assert Blend().join(soft, soft) == Joint(73, 0, overlap=8)


def test_noise_that_is_longer_than_what_is_stored() -> None:
    noise = EDGE / 10 + 5
    noisy = piece((noise, -65), (60, LOUD), (noise, -65))
    assert Blend().join(noisy, noisy) == Joint(noisy.length, 0, overlap=8)


@pytest.mark.parametrize(
    "other", [Piece(50.0), piece((50, -100)), Piece(50.0, levels=Levels(50.0))]
)
def test_file_without_a_measurement_or_sound_is_left_as_it_is(other: Piece) -> None:
    assert Blend().join(other, SONG) == Joint(50, 2)
    assert Blend().join(SONG, other) == Joint(62, 0)


def test_tracks_that_follow_each_other_on_their_album() -> None:
    one, two, three = (
        piece((2, -100), (60, LOUD), (4, -100), album="a", position=i) for i in (1, 2, 3)
    )
    assert choose(one, two).join(one, two) == Joint(66, 0)
    assert isinstance(choose(two, three), Append)
    for a, b in ((one, three), (two, one), (one, one)):
        assert choose(a, b) == Blend()


def fading(seconds: float) -> Piece:
    """It loses 60 dB in this time at the same rate, and then there is silence."""
    steps = round(seconds * 10)
    return piece(
        (60, LOUD), *((0.1, LOUD - 60 * i / steps) for i in range(steps)), (3, -100)
    )


def test_next_track_begins_when_this_one_has_faded_away() -> None:
    joint = Blend().join(fading(6), SONG)
    # 45 dB are lost after 4.5 s, 15 dB after 1.5 s.
    assert joint.end == pytest.approx(64.5, abs=0.11)
    assert joint.begin == 2
    assert joint.overlap == pytest.approx(3.0)
    assert Blend(quiet=20).join(fading(6), SONG).overlap == pytest.approx(2.5)
    assert Blend(quiet=10).join(fading(6), SONG).overlap == pytest.approx(3.5)


def test_quiet_beginning_is_played_under_the_track_before() -> None:
    late = piece((1, -100), (1.4, LOUD - 30), (60, LOUD))
    joint = Blend().join(SONG, late)
    assert (joint.end, joint.begin) == (62, 1)
    assert joint.overlap == pytest.approx(1.4)
    # It is loud when the other one has become quiet.
    assert Blend().join(fading(6), late).overlap == pytest.approx(3.0 + 1.4)
    assert Blend().join(fading(30), late).overlap == 8


def test_only_a_part_of_a_quiet_intro_is_played_under_the_track_before() -> None:
    intro = piece((20, LOUD - 30), (60, LOUD))
    assert Blend().join(SONG, intro) == Joint(62, 0, overlap=2)
    soft = piece((5, LOUD - 15), (60, LOUD))
    assert Blend().join(SONG, soft) == Joint(62, 0)


def test_quiet_beginning_is_left_alone() -> None:
    late = replace(piece((1.4, LOUD - 30), (60, LOUD)), album="a", position=2)
    before = replace(SONG, album="a", position=1)
    assert choose(before, late).join(before, late) == Joint(SONG.length, 0)
    other = replace(SONG, album="b", position=1)
    assert choose(other, late, Blending.OFF).join(other, late) == Joint(SONG.length, 0)
    clip = Piece(10.0)
    assert choose(clip, late).join(clip, late) == Joint(10, 0)
    unmeasured = Piece(50.0, album="b")
    assert choose(unmeasured, late).join(unmeasured, late) == Joint(50, 0)


def test_last_step_of_a_file_is_short() -> None:
    levels = [LOUD] * 100 + [LOUD - 50]
    one = Piece(10.02, levels=evaluate(levels, 10.02))
    assert Blend().join(one, SONG) == Joint(10.0, 2)
    levels = [LOUD] * 100 + [LOUD - 30]
    one = Piece(10.02, levels=evaluate(levels, 10.02))
    joint = Blend().join(one, SONG)
    assert (joint.end, joint.overlap) == (10.02, pytest.approx(0.02))


def test_blending_of_a_playlist() -> None:
    song = replace(fading(6), album="a", position=1)
    other = replace(SONG, album="b", position=2)
    overlaps = {b: choose(song, other, b).join(song, other).overlap for b in Blending}
    assert overlaps == pytest.approx({"tight": 3.5, "normal": 3, "loose": 2.5, "off": 0})
    whole = choose(song, other, Blending.OFF).join(song, other)
    assert whole == Joint(song.length, 0)
    # An album is played as it is, whatever was chosen.
    following = replace(other, album="a")
    assert all(isinstance(choose(song, following, b), Append) for b in Blending)
    clip = Piece(10.0)
    assert choose(song, clip, Blending.TIGHT).join(song, clip).overlap == 0


def test_overlap_has_limits() -> None:
    assert Blend().join(fading(30), SONG).overlap == 8
    assert Blend().join(SONG, SONG).overlap == 0
    short = piece((2, -100), (6, LOUD), (2, -100))
    assert Blend().join(fading(30), short).overlap == 3


def test_announcements_do_not_overlap() -> None:
    song = replace(fading(6), album="a", position=1)
    clip = Piece(10.0)
    end = Blend().join(song, SONG).end
    assert choose(song, clip).join(song, clip) == Joint(end, 0)
    assert choose(clip, song).join(clip, song) == Joint(10, 0)
