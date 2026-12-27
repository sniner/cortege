"""Playlists as directed graphs, and the random walk through them."""

import random
from collections import defaultdict
from collections.abc import Iterable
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
    """One place in a playlist. The same track may be in several places."""

    id: str
    track: str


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

    def walk(self, rng: random.Random, after: str = START) -> list[Node]:
        """Choose the tracks that follow the node after, up to the end."""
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
