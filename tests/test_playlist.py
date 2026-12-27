import random
from collections import Counter

import pytest

from cortege.playlist import END, START, Edge, Node, Playlist, PlaylistError


def playlist(*edges: tuple[str, str] | tuple[str, str, float]) -> Playlist:
    ids = dict.fromkeys(id for e in edges for id in e[:2] if id not in (START, END))
    nodes = [Node(id, f"track-{id}") for id in ids]
    weighted = [e if len(e) == 3 else (*e, 1.0) for e in edges]
    return Playlist(nodes, [Edge(a, b, weight) for a, b, weight in weighted])


@pytest.fixture
def branching() -> Playlist:
    """a, then b (weight 1) or c and d (weight 3), then e."""
    return playlist(
        (START, "a"),
        ("a", "b", 1.0),
        ("a", "c", 3.0),
        ("c", "d"),
        ("b", "e"),
        ("d", "e"),
        ("e", END),
    )


def test_walk_follows_a_single_path_in_order():
    nodes = playlist((START, "a"), ("a", "b"), ("b", END)).walk(random.Random(1))
    assert [n.track for n in nodes] == ["track-a", "track-b"]


def test_walk_keeps_the_tracks_of_a_branch_together(branching: Playlist):
    rng = random.Random(1)
    paths = Counter("".join(n.id for n in branching.walk(rng)) for _ in range(4000))
    assert set(paths) == {"abe", "acde"}
    assert paths["acde"] / 4000 == pytest.approx(0.75, abs=0.03)


def test_walk_can_continue_after_a_track(branching: Playlist):
    assert [n.id for n in branching.walk(random.Random(1), after="c")] == ["d", "e"]
    assert branching.walk(random.Random(1), after="e") == []


def test_probabilities(branching: Playlist):
    assert branching.probabilities() == pytest.approx(
        {"a": 1.0, "b": 0.25, "c": 0.75, "d": 0.75, "e": 1.0}
    )


def test_the_first_track_and_the_end_can_be_left_to_chance():
    p = playlist((START, "a"), (START, "b"), ("a", "b"), ("a", END), ("b", END))
    assert p.probabilities() == pytest.approx({"a": 0.5, "b": 0.75})


def test_the_same_track_can_be_in_two_places():
    nodes = [Node("1", "x"), Node("2", "x")]
    p = Playlist(nodes, [Edge(START, "1"), Edge("1", "2"), Edge("2", END)])
    assert [n.track for n in p.walk(random.Random(1))] == ["x", "x"]


@pytest.mark.parametrize(
    ("edges", "message"),
    [
        ([(START, "a"), ("a", "b"), ("b", "a"), ("b", END)], "circle"),
        ([(START, "a"), ("a", "a"), ("a", END)], "circle"),
        ([(START, "a"), ("a", END), ("a", "b")], "nothing comes after 'b'"),
        ([(START, "a"), ("a", END), ("b", END)], "nothing leads to 'b'"),
        ([(START, "a"), ("a", END), ("a", END)], "twice"),
        ([(START, "a"), ("a", END, 0.0)], "weight"),
        ([(START, "a"), ("a", END, float("nan"))], "weight"),
        ([(START, "a"), ("a", END), (END, "a")], "after the end"),
        ([], "empty"),
    ],
)
def test_graphs_that_cannot_be_played(
    edges: list[tuple[str, str]],
    message: str,
):
    with pytest.raises(PlaylistError, match=message):
        playlist(*edges)


def test_an_edge_to_an_unknown_node_is_refused():
    with pytest.raises(PlaylistError, match="no node 'b'"):
        Playlist([Node("a", "x")], [Edge(START, "a"), Edge("a", "b")])
