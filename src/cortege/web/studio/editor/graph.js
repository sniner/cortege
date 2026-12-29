// The graph of a playlist, without any display code. A graph never changes: every method
// that changes something returns a new one, or throws an Error with the reason why not.

export const START = "start";
export const END = "end";

const round = (w) => Math.round(w * 1000) / 1000;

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

  #with(id, ref, edges) {
    return new Graph({ ...this.nodes, [id]: ref }, edges);
  }

  insertAfter(place, id, ref) {
    const edges = this.edges.map((e) => (e.s === place ? { ...e, s: id } : e));
    return this.#with(id, ref, [...edges, { s: place, t: id, w: 1 }]);
  }

  insertBefore(place, id, ref) {
    const edges = this.edges.map((e) => (e.t === place ? { ...e, t: id } : e));
    return this.#with(id, ref, [...edges, { s: id, t: place, w: 1 }]);
  }

  /** A new branch next to place, with the same predecessors and successors. */
  insertBeside(place, id, ref) {
    return this.#with(id, ref, [
      ...this.edges,
      ...this.before(place).map((e) => ({ s: e.s, t: id, w: 1 })),
      ...this.after(place).map((e) => ({ s: id, t: e.t, w: e.w })),
    ]);
  }

  /** A new branch that starts after s and ends where all ways from s meet again. */
  insertBranch(s, id, ref) {
    return this.#with(id, ref, [...this.edges, { s, t: id, w: 1 }, { s: id, t: this.#rejoin(s), w: 1 }]);
  }

  insertOnEdge({ s, t }, id, ref) {
    const edges = this.edges.map((e) => (e.s === s && e.t === t ? { ...e, t: id } : e));
    return this.#with(id, ref, [...edges, { s: id, t, w: 1 }]);
  }

  /** Put something to a place: { how, id } or, for "edge", { how, edge }. */
  insert(place, id, ref) {
    if (place.how === "before") return this.insertBefore(place.id, id, ref);
    if (place.how === "after") return this.insertAfter(place.id, id, ref);
    if (place.how === "branch") return this.insertBranch(place.id, id, ref);
    if (place.how === "beside") return this.insertBeside(place.id, id, ref);
    return this.insertOnEdge(place.edge, id, ref);
  }

  /** The first node after s that every way from s passes. */
  #rejoin(s) {
    const share = new Map([[s, 1]]);
    for (const id of this.layout().order) {
      const p = share.get(id);
      if (!p) continue;
      if (id !== s && p > 1 - 1e-9) return id;
      const ways = this.after(id);
      const total = ways.reduce((sum, e) => sum + e.w, 0);
      for (const e of ways) share.set(e.t, (share.get(e.t) ?? 0) + (p * e.w) / total);
    }
    return END;
  }

  /** Take a node out and close the gap. If the node was a branch of its own, the branch
   * disappears: no direct edge replaces it. */
  remove(id) {
    const outs = this.after(id);
    const total = outs.reduce((sum, e) => sum + e.w, 0);
    const edges = this.edges.filter((e) => e.s !== id && e.t !== id);
    const healed = [];
    for (const i of this.before(id)) {
      const otherWays = edges.some((e) => e.s === i.s);
      for (const o of outs) {
        const otherOrigins = edges.some((e) => e.t === o.t);
        if (otherWays && otherOrigins) continue;
        healed.push({ s: i.s, t: o.t, w: round((i.w * o.w) / total) });
      }
    }
    const { [id]: _, ...nodes } = this.nodes;
    return new Graph(nodes, [...edges, ...healed]);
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
    return new Graph(this.nodes, this.edges.flatMap((e) => {
      if (e.t !== t || e.s === s) return [e];
      return this.edge(e.s, next) ? [] : [{ ...e, t: next }];
    }));
  }

  /** Let a branch end at another node. The node it led to so far needs a second way in. */
  redirect(s, t, to) {
    if (this.before(t).length < 2) throw new Error("Nothing else would lead there any more.");
    const { w } = this.edge(s, t);
    const edges = this.connect(s, to).edges.filter((e) => e.s !== s || e.t !== t);
    return new Graph(this.nodes, edges.map((e) => (e.s === s && e.t === to ? { ...e, w } : e)));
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
