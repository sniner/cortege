// The graph of a playlist, without any display code. A graph never changes: every method
// that changes something returns a new one, or throws an Error with the reason why not.

export const START = "start";
export const END = "end";

const PLACE = "/"; // of the graph that is being inserted; no id of a node has a slash

/** Never 0, because that is not a weight. */
const round = (w) => Math.max(Math.round(w * 1000), 1) / 1000;

/** Let an edge with the weight w go on as several ways. If it was the only one from where
 * it comes (alone), they keep their weights, otherwise they share its own. */
function share(w, alone, ways) {
  // One edge after another: neither weight has an effect yet, but it may when a branch is added.
  if (alone && ways.length === 1) return [{ ...ways[0], w: round(w * ways[0].w) }];
  const total = ways.reduce((sum, e) => sum + e.w, 0);
  return alone ? ways : ways.map((e) => ({ ...e, w: round((w * e.w) / total) }));
}

/** Make one edge of those that lead from the same node to the same one, with the sum of their
 * weights. If that is more than 1, all edges from there are scaled, so the chances stay. */
function merged(edges) {
  const found = new Map();
  const most = new Map();
  for (const { s, t, w } of edges) {
    const sum = (found.get(`${s}>${t}`)?.w ?? 0) + w;
    found.set(`${s}>${t}`, { s, t, w: sum });
    most.set(s, Math.max(most.get(s) ?? 1, sum));
  }
  return [...found.values()].map((e) => ({ ...e, w: round(e.w / most.get(e.s)) }));
}

export class Graph {
  #outs = new Map([[START, []], [END, []]]);
  #ins = new Map([[START, []], [END, []]]);
  #layout = null;

  /** nodes: { id: reference of what is played there }, edges: [{ s, t, w }], from s to t
   * with the weight w */
  constructor(nodes, edges) {
    this.nodes = nodes;
    this.edges = edges;
    for (const id of Object.keys(nodes)) {
      this.#outs.set(id, []);
      this.#ins.set(id, []);
    }
    for (const e of edges) {
      this.#outs.get(e.s).push(e);
      this.#ins.get(e.t).push(e);
    }
  }

  after = (id) => this.#outs.get(id);
  before = (id) => this.#ins.get(id);
  has = (id) => this.nodes[id] !== undefined;
  edge = (s, t) => this.edges.find((e) => e.s === s && e.t === t);
  get size() {
    return Object.keys(this.nodes).length;
  }

  /** Whether some way leads from one node to another. */
  reaches(from, to) {
    const todo = [from];
    const seen = new Set();
    while (todo.length) {
      const id = todo.pop();
      if (id === to) return true;
      if (seen.has(id)) continue;
      seen.add(id);
      for (const e of this.after(id)) todo.push(e.t);
    }
    return false;
  }

  /** A graph of some references, one after the other. */
  static chain(refs) {
    const way = [START, ...refs.keys(), END].map(String);
    return new Graph(Object.fromEntries(refs.entries()), way.slice(1).map((t, i) => ({ s: way[i], t, w: 1 })));
  }

  /** The same graph with other ids: rename(id) returns the new one. */
  renamed(rename) {
    const names = new Map([[START, START], [END, END]]);
    for (const id of Object.keys(this.nodes)) names.set(id, rename(id));
    return new Graph(
      Object.fromEntries(Object.entries(this.nodes).map(([id, ref]) => [names.get(id), ref])),
      this.edges.map(({ s, t, w }) => ({ s: names.get(s), t: names.get(t), w })));
  }

  /** Put another graph to a place: { how, id } or, for "edge", { how, edge }. "beside" makes
   * a branch next to a node, "branch" one that starts after it and ends where all ways
   * from there meet again. */
  insert(place, part) {
    const { how, id, edge } = place;
    if (edge ? !this.edge(edge.s, edge.t) : !this.after(id)) throw new Error("This place is no longer in the playlist.");
    const into = (s, w = 1) => ({ s, t: PLACE, w });
    const outOf = (t, w = 1) => ({ s: PLACE, t, w });
    const { edges } = this;
    const ways = {
      before: () => [...edges.map((e) => (e.t === id ? into(e.s, e.w) : e)), outOf(id)],
      after: () => [...edges.map((e) => (e.s === id ? outOf(e.t, e.w) : e)), into(id)],
      beside: () => [...edges, ...this.before(id).map((e) => into(e.s)), ...this.after(id).map((e) => outOf(e.t, e.w))],
      branch: () => [...edges, into(id), outOf(this.#rejoin(id))],
      edge: () => [...edges.map((e) => (e.s === edge.s && e.t === edge.t ? into(e.s, e.w) : e)), outOf(edge.t)],
    }[how]();
    return new Graph({ ...this.nodes, [PLACE]: null }, ways).#fill(part);
  }

  /** Replace the node PLACE by another graph. What led there leads to its first nodes, and
   * its last ones lead to what came after. */
  #fill(part) {
    const edges = [];
    const add = (s, t, w) => edges.push({ s, t, w });
    const [first, next] = [part.after(START), this.after(PLACE)];
    const leave = (s, w, alone) => share(w, alone, next).forEach((e) => add(s, e.t, e.w));
    for (const { s, t, w } of this.edges) {
      if (s === PLACE) continue;
      if (t !== PLACE) {
        add(s, t, w);
        continue;
      }
      for (const e of share(w, this.after(s).length === 1, first)) {
        if (e.t === END) leave(s, e.w, false);
        else add(s, e.t, e.w);
      }
    }
    for (const { s, t, w } of part.edges) {
      if (s === START) continue;
      if (t === END) leave(s, w, part.after(s).length === 1);
      else add(s, t, w);
    }
    const { [PLACE]: _, ...nodes } = this.nodes;
    return new Graph({ ...nodes, ...part.nodes }, merged(edges));
  }

  /** Some of the nodes (a set of ids) as a graph of their own. A branching goes along with
   * its weights if all of its branches are among them. The rest is one after the other, in
   * the order of the rows. */
  part(ids) {
    return this.#pieces(ids).reduce((whole, piece) => whole.insert({ how: "before", id: END }, piece), EMPTY);
  }

  /** What part() makes of the nodes: whether it has branches, and whether nodes of
   * different branches come one after the other in it. */
  fate(ids) {
    const pieces = this.#pieces(ids);
    const any = (piece) => Object.keys(piece.nodes)[0];
    return {
      branches: pieces.some((piece) => piece.branches),
      lined: pieces.slice(1).some((piece, i) => !this.reaches(any(pieces[i]), any(piece))),
    };
  }

  /** Whether there is a place with more than one way to go on. */
  get branches() {
    return [...this.#outs.values()].some((ways) => ways.length > 1);
  }

  /** The graphs that part() puts together: whole branchings and single nodes. */
  #pieces(ids) {
    const { order } = this.layout();
    const chosen = order.filter((id) => ids.has(id));
    const pieces = new Map();
    // The largest ones first, as they have the others in them.
    const branchings = (chosen.length > 1 ? order : []).filter((id) => this.after(id).length > 1)
      .map((id) => this.#branching(id)).filter((b) => b.isWithin(ids))
      .sort((a, b) => b.inner.size - a.inner.size);
    for (const { inner, graph } of branchings) {
      if (![...inner].some((id) => pieces.has(id))) for (const id of inner) pieces.set(id, graph);
    }
    return [...new Set(chosen.map((id) => pieces.get(id) ?? Graph.chain([this.nodes[id]]).renamed(() => id)))];
  }

  /** What is between a node with several ways and the one where they meet again. */
  #branching(from) {
    const to = this.#rejoin(from);
    const inner = new Set();
    const todo = this.after(from).map((e) => e.t);
    while (todo.length) {
      const id = todo.pop();
      if (id === to || inner.has(id)) continue;
      inner.add(id);
      todo.push(...this.after(id).map((e) => e.t));
    }
    const edges = this.edges.filter((e) => e.s === from || inner.has(e.s))
      .map((e) => ({ s: e.s === from ? START : e.s, t: e.t === to ? END : e.t, w: e.w }));
    const graph = new Graph(Object.fromEntries([...inner].map((id) => [id, this.nodes[id]])), edges);
    const isWithin = (ids) => {
      if (![...inner].every((id) => ids.has(id))) return false;
      // A single branch beside a direct way is a branching only together with both ends.
      const branches = this.after(from).filter((e) => e.t !== to).length;
      return branches > 1 || [from, to].every((id) => !this.has(id) || ids.has(id));
    };
    return { inner, graph, isWithin };
  }

  /** The graph without some of its nodes (a set of ids). */
  without(ids) {
    return this.layout().order.filter((id) => ids.has(id)).reduce((graph, id) => graph.remove(id), this);
  }

  /** The first node after s that every way from s passes. */
  #rejoin(s) {
    const chance = new Map([[s, 1]]);
    for (const id of this.layout().order) {
      const p = chance.get(id);
      if (!p) continue;
      if (id !== s && p > 1 - 1e-9) return id;
      const ways = this.after(id);
      const total = ways.reduce((sum, e) => sum + e.w, 0);
      for (const e of ways) chance.set(e.t, (chance.get(e.t) ?? 0) + (p * e.w) / total);
    }
    return END;
  }

  /** Take a node out and close the gap. If the node was a branch of its own, the branch
   * disappears: no direct edge replaces it. */
  remove(id) {
    const outs = this.after(id);
    const edges = this.edges.filter((e) => e.s !== id && e.t !== id);
    const heal = (i) => {
      const otherWays = edges.some((e) => e.s === i.s);
      // Without another way the weight of this one has no meaning any more.
      return share(otherWays ? i.w : 1, !otherWays, outs)
        .filter((o) => !otherWays || !edges.some((e) => e.t === o.t))
        .map((o) => ({ s: i.s, t: o.t, w: o.w }));
    };
    const { [id]: _, ...nodes } = this.nodes;
    // The order of the edges is that of the lanes, so a branch without its first node stays where it is.
    return new Graph(nodes, this.edges.flatMap((e) => (e.t === id ? heal(e) : e.s === id ? [] : [e])));
  }

  /** The nodes that connect() accepts as t. */
  targets(s) {
    return [...Object.keys(this.nodes), END].filter((t) => !this.edge(s, t) && !this.reaches(t, s));
  }

  connect(s, t) {
    if (s === END || t === START) throw new Error("Nothing can come before the start or after the end.");
    if (this.edge(s, t)) throw new Error("There is such a branch already.");
    if (this.reaches(t, s)) throw new Error("That would make a circle.");
    return new Graph(this.nodes, [...this.edges, { s, t, w: 1 }]);
  }

  /** Take t, where branches meet, into the one that comes from s. The others now lead to
   * where all ways from t meet again. */
  absorb(s, t) {
    const next = this.#rejoin(t);
    return new Graph(this.nodes, merged(this.edges.map((e) => (e.t !== t || e.s === s ? e : { ...e, t: next }))));
  }

  /** Let a branch end at another node. The node it led to so far needs a second way in. */
  redirect(s, t, to) {
    if (this.before(t).length < 2) throw new Error("Nothing else would lead there any more.");
    this.connect(s, to); // throws an Error if that is not possible
    return new Graph(this.nodes, this.edges.map((e) => (e.s === s && e.t === t ? { ...e, t: to } : e)));
  }

  /** Remove an edge and everything that can no longer be reached without it. */
  cut(s, t) {
    if (this.after(s).length < 2) throw new Error("Nothing would come after that any more.");
    let edges = this.edges.filter((e) => !(e.s === s && e.t === t));
    const nodes = { ...this.nodes };
    for (;;) {
      const lost = Object.keys(nodes).find((id) => !edges.some((e) => e.t === id));
      if (!lost) return new Graph(nodes, edges);
      delete nodes[lost];
      edges = edges.filter((e) => e.s !== lost);
    }
  }

  setWeight(s, t, w) {
    return new Graph(this.nodes, this.edges.map((e) => (e.s === s && e.t === t ? { ...e, w } : e)));
  }

  /** Rows from top to bottom, every node below its predecessors and every branch in
   * consecutive rows, and a lane for each node and edge, as in `git log --graph`. */
  layout() {
    return (this.#layout ??= this.#arrange());
  }

  /** The first of some nodes from a row on, down or up; after the last row comes the first. */
  #search(wanted, start, by) {
    const { order } = this.layout();
    const at = (i) => order[(start + i * by + 2 * order.length) % order.length];
    return order.map((_, i) => at(i)).find((id) => wanted.has(id));
  }

  /** The first of the wanted nodes (a set) in the rows from that of id on. */
  nearest = (wanted, id) => this.#search(wanted, Math.max(this.layout().order.indexOf(id), 0), 1);
  /** The same, but after id, or before it if by is -1. */
  next = (wanted, id, by = 1) => this.#search(wanted, this.layout().order.indexOf(id) + by, by);

  #arrange() {
    const missing = new Map([...this.#ins].map(([id, list]) => [id, list.length]));
    const stack = [START];
    const order = [];
    while (stack.length) {
      const id = stack.pop();
      order.push(id);
      for (const e of [...this.after(id)].reverse()) {
        missing.set(e.t, missing.get(e.t) - 1);
        if (missing.get(e.t) === 0) stack.push(e.t);
      }
    }
    const lanes = [];
    const lane = new Map();
    const edges = [];
    const free = (from) => {
      let i = from;
      while (lanes[i]) i++;
      return i;
    };
    for (const id of order) {
      const arriving = lanes.flatMap((e, i) => (e && e.t === id ? [i] : []));
      const own = arriving.length ? Math.min(...arriving) : free(0);
      for (const i of arriving) lanes[i] = null;
      lane.set(id, own);
      this.after(id).forEach((e, n) => {
        const i = n === 0 ? own : free(own + 1);
        lanes[i] = e;
        edges.push({ ...e, lane: i });
      });
    }
    return { order, lane, edges, width: lanes.length };
  }

  /** For every node how likely one round passes it. */
  chances() {
    const { order } = this.layout();
    const p = new Map(order.map((id) => [id, 0]));
    p.set(START, 1);
    for (const id of order) {
      const total = this.after(id).reduce((sum, e) => sum + e.w, 0);
      for (const e of this.after(id)) p.set(e.t, p.get(e.t) + (p.get(id) * e.w) / total);
    }
    return p;
  }

  /** Shortest, longest and average duration of a round; lengthOf(id) is that of a node. */
  length(lengthOf) {
    const rest = new Map();
    for (const id of [...this.layout().order].reverse()) {
      const own = lengthOf(id);
      const next = this.after(id);
      const total = next.reduce((sum, e) => sum + e.w, 0);
      const of = (key) => next.map((e) => rest.get(e.t)[key]);
      rest.set(id, next.length ? {
        shortest: own.shortest + Math.min(...of("shortest")),
        longest: own.longest + Math.max(...of("longest")),
        average: own.average + next.reduce((sum, e) => sum + (rest.get(e.t).average * e.w) / total, 0),
      } : own);
    }
    return rest.get(START);
  }

  /** One round, chosen by chance: the ids of its nodes. */
  walk(random = Math.random) {
    const path = [START];
    while (path.at(-1) !== END) {
      const next = this.after(path.at(-1));
      let r = random() * next.reduce((sum, e) => sum + e.w, 0);
      path.push((next.find((e) => (r -= e.w) < 0) ?? next.at(-1)).t);
    }
    return path;
  }
}

const EMPTY = Graph.chain([]);
