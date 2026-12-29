"""Playlists as directed graphs, and the random walk through them."""

import random
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from math import isfinite

# Reserved node ids. A walk begins at START and is over when it reaches END. As
# both are ordinary nodes, a playlist can begin with a choice of tracks, and any
# track can be the last one, without a special case.
START = "start"
END = "end"


class PlaylistError(ValueError):
    """A graph that cannot be played."""


@dataclass(frozen=True)
class Node:
    """One place in a playlist, for a track or for another playlist, which is then played
    from its start to its end. The same one may be in several places."""

    id: str
    track: str = ""
    playlist: int | None = None


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    weight: float = 1.0


class Playlist:
    """A checked, immutable playlist.

    Raises PlaylistError unless every node is on a path from START to END and
    there is no cycle. This guarantees that every walk reaches END.
    """

    def __init__(self, nodes: Iterable[Node], edges: Iterable[Edge]) -> None:
        self.nodes: dict[str, Node] = {}
        for node in nodes:
            if node.id in (START, END):
                raise PlaylistError(f"the node id {node.id!r} is reserved")
            if node.id in self.nodes:
                raise PlaylistError(f"the node id {node.id!r} is used twice")
            if "/" in node.id:
                raise PlaylistError(f"the node id {node.id!r} contains a slash")
            if bool(node.track) == (node.playlist is not None):
                raise PlaylistError(f"{node.id!r} needs either a track or a playlist")
            self.nodes[node.id] = node
        self._out: defaultdict[str, list[Edge]] = defaultdict(list)
        self._in: defaultdict[str, list[Edge]] = defaultdict(list)
        for edge in edges:
            self._add(edge)
        # Nodes in an order in which every node comes after its predecessors.
        self.order: tuple[str, ...] = self._sort()
        self._check_connected()

    def _add(self, edge: Edge) -> None:
        for end in (edge.source, edge.target):
            if end not in self.nodes and end not in (START, END):
                raise PlaylistError(f"there is no node {end!r}")
        if edge.source == END or edge.target == START:
            raise PlaylistError("nothing can come before the start or after the end")
        if any(e.target == edge.target for e in self._out[edge.source]):
            raise PlaylistError(f"{edge.source!r} leads to {edge.target!r} twice")
        if not isfinite(edge.weight) or edge.weight <= 0:
            raise PlaylistError(f"the weight {edge.weight} is not greater than zero")
        self._out[edge.source].append(edge)
        self._in[edge.target].append(edge)

    def _sort(self) -> tuple[str, ...]:
        sorter: TopologicalSorter[str] = TopologicalSorter()
        for id in (START, *self.nodes, END):
            sorter.add(id, *(e.source for e in self.before(id)))
        try:
            return tuple(sorter.static_order())
        except CycleError as e:
            raise PlaylistError(f"the tracks {e.args[1]} form a circle") from e

    def _check_connected(self) -> None:
        for id in self.nodes:
            if not self.before(id):
                raise PlaylistError(f"nothing leads to {id!r}")
            if not self.after(id):
                raise PlaylistError(f"nothing comes after {id!r}")
        if not self.after(START):
            raise PlaylistError("the playlist is empty")

    def after(self, id: str) -> tuple[Edge, ...]:
        return tuple(self._out.get(id, ()))

    def before(self, id: str) -> tuple[Edge, ...]:
        return tuple(self._in.get(id, ()))

    def contained(self) -> list[int]:
        """The playlists in this one, each of them once, in the order they are played."""
        nodes = (self.nodes[id] for id in self.order if id in self.nodes)
        return list(dict.fromkeys(n.playlist for n in nodes if n.playlist is not None))

    def walk(self, rng: random.Random, after: str = START) -> list[Node]:
        """Choose the nodes that follow the node after, up to the end."""
        path: list[Node] = []
        id = after
        while edges := self.after(id):
            id = rng.choices(edges, [e.weight for e in edges])[0].target
            if id != END:
                path.append(self.nodes[id])
        return path

    def probabilities(self) -> dict[str, float]:
        """Return for every node how likely a walk from START passes it."""
        chance: defaultdict[str, float] = defaultdict(float, {START: 1.0})
        for id in self.order:
            edges = self.after(id)
            total = sum(e.weight for e in edges)
            for edge in edges:
                chance[edge.target] += chance[id] * edge.weight / total
        return {id: chance[id] for id in self.nodes}


@dataclass(frozen=True)
class Step:
    """A track in a walk. node is the way to it: the ids of the nodes from the outermost
    playlist to the one with the track, with slashes between them."""

    node: str
    track: str


@dataclass(frozen=True)
class Length:
    """Of one round, in seconds."""

    shortest: float = 0.0
    average: float = 0.0
    longest: float = 0.0


class Nested:
    """A playlist together with all playlists in it.

    playlists has all of them by their number. None may contain itself, not even
    through others.
    """

    def __init__(self, root: int, playlists: Mapping[int, Playlist]) -> None:
        self.root = root
        self.playlists = playlists

    def walk(self, rng: random.Random) -> list[Step]:
        return list(self._steps(self.root, rng, START, ""))

    def walk_after(self, node: str, rng: random.Random) -> list[Step] | None:
        """Go on after a step of an earlier walk, or return None if its outermost node
        is gone. If only an inner one is, the walk goes on after what is left."""
        places = self.places(node)
        if not places:
            return None
        steps: list[Step] = []
        for depth in range(len(places), 0, -1):
            playlist, id = places[depth - 1]
            way = "".join(f"{outer}/" for _, outer in places[: depth - 1])
            steps += self._steps(playlist, rng, id, way)
        return steps

    def places(self, node: str) -> list[tuple[int, str]]:
        """The playlists on the way to a step, each with the node in it."""
        found: list[tuple[int, str]] = []
        inner: int | None = self.root
        for id in node.split("/"):
            playlist = self.playlists.get(inner) if inner is not None else None
            if inner is None or playlist is None or id not in playlist.nodes:
                break
            found.append((inner, id))
            inner = playlist.nodes[id].playlist
        return found

    def step(self, node: str) -> Step | None:
        """The step of an earlier walk as it is now, or None if it is gone."""
        places = self.places(node)
        if len(places) != node.count("/") + 1:
            return None
        playlist, id = places[-1]
        track = self.playlists[playlist].nodes[id].track
        return Step(node, track) if track else None

    def _steps(self, id: int, rng: random.Random, after: str, way: str) -> Iterator[Step]:
        for node in self.playlists[id].walk(rng, after):
            if node.playlist is None:
                yield Step(way + node.id, node.track)
            else:
                yield from self._steps(node.playlist, rng, START, f"{way}{node.id}/")

    def tracks(self) -> list[str]:
        """The tracks in all of the playlists, from the first to the last."""
        return list(self._tracks(self.root))

    def _tracks(self, id: int) -> Iterator[str]:
        playlist = self.playlists[id]
        for name in playlist.order:
            if (node := playlist.nodes.get(name)) is None:
                continue
            if node.playlist is None:
                yield node.track
            else:
                yield from self._tracks(node.playlist)

    def length(self, seconds: Mapping[str, float]) -> Length:
        """seconds has the lengths of the tracks; one that is not in it counts as 0."""
        return self._length(self.root, seconds, {})

    def _length(
        self, id: int, seconds: Mapping[str, float], known: dict[int, Length]
    ) -> Length:
        if id in known:
            return known[id]
        playlist = self.playlists[id]
        rest = {END: Length()}
        for name in reversed(playlist.order):
            if not (edges := playlist.after(name)):
                continue
            node = playlist.nodes.get(name)
            if node is None:
                own = Length()
            elif node.playlist is None:
                own = Length(*[seconds.get(node.track, 0.0)] * 3)
            else:
                own = self._length(node.playlist, seconds, known)
            total = sum(e.weight for e in edges)
            rest[name] = Length(
                own.shortest + min(rest[e.target].shortest for e in edges),
                own.average
                + sum(rest[e.target].average * e.weight for e in edges) / total,
                own.longest + max(rest[e.target].longest for e in edges),
            )
        known[id] = rest[START]
        return known[id]
