// The playlist graph without any display code: { nodes: {id: track}, edges: [{s, t, w}] }.
// A track is named by the id of its album, a slash and its own id.
// Every change returns a new graph; an Error carries the reason why it is not possible.

export const START = "start";
export const END = "end";

export const after = (g, id) => g.edges.filter((e) => e.s === id);
export const before = (g, id) => g.edges.filter((e) => e.t === id);

export function reaches(g, from, to) {
  const todo = [from];
  const seen = new Set();
  while (todo.length) {
    const id = todo.pop();
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    for (const e of after(g, id)) todo.push(e.t);
  }
  return false;
}

export const insertAfter = (g, ref, id, track) => ({
  nodes: { ...g.nodes, [id]: track },
  edges: [
    ...g.edges.map((e) => (e.s === ref ? { ...e, s: id } : e)),
    { s: ref, t: id, w: 1 },
  ],
});

export const insertBefore = (g, ref, id, track) => ({
  nodes: { ...g.nodes, [id]: track },
  edges: [
    ...g.edges.map((e) => (e.t === ref ? { ...e, t: id } : e)),
    { s: id, t: ref, w: 1 },
  ],
});

// A new branch next to ref, with the same predecessors and successors.
export const insertBeside = (g, ref, id, track) => ({
  nodes: { ...g.nodes, [id]: track },
  edges: [
    ...g.edges,
    ...before(g, ref).map((e) => ({ s: e.s, t: id, w: 1 })),
    ...after(g, ref).map((e) => ({ s: id, t: e.t, w: e.w })),
  ],
});

// The first node after s that every way from s passes.
export function rejoin(g, s) {
  const share = new Map([[s, 1]]);
  for (const id of layout(g).order) {
    const p = share.get(id);
    if (!p) continue;
    if (id !== s && p > 1 - 1e-9) return id;
    const ways = after(g, id);
    const total = ways.reduce((sum, e) => sum + e.w, 0);
    for (const e of ways) share.set(e.t, (share.get(e.t) ?? 0) + (p * e.w) / total);
  }
  return END;
}

// A new branch that starts after s and ends where all ways from s meet again.
export const insertBranch = (g, s, id, track) => ({
  nodes: { ...g.nodes, [id]: track },
  edges: [...g.edges, { s, t: id, w: 1 }, { s: id, t: rejoin(g, s), w: 1 }],
});

export const insertOnEdge = (g, s, t, id, track) => ({
  nodes: { ...g.nodes, [id]: track },
  edges: [
    ...g.edges.map((e) => (e.s === s && e.t === t ? { ...e, t: id } : e)),
    { s: id, t, w: 1 },
  ],
});

// Puts tracks one after the other to a place: { how, id } or, for "edge", { how, edge }.
// make() returns a new node id.
export function insert(g, place, tracks, make) {
  const [first, ...rest] = tracks;
  let id = make();
  const { how, edge } = place;
  if (how === "before") g = insertBefore(g, place.id, id, first);
  else if (how === "after") g = insertAfter(g, place.id, id, first);
  else if (how === "branch") g = insertBranch(g, place.id, id, first);
  else if (how === "beside") g = insertBeside(g, place.id, id, first);
  else g = insertOnEdge(g, edge.s, edge.t, id, first);
  for (const track of rest) {
    const next = make();
    g = insertAfter(g, id, next, track);
    id = next;
  }
  return { graph: g, last: id };
}

// Takes a node out and closes the gap. If the node was a branch of its own, the
// branch disappears: no direct edge replaces it.
export function remove(g, id) {
  const ins = before(g, id);
  const outs = after(g, id);
  const total = outs.reduce((sum, e) => sum + e.w, 0);
  const edges = g.edges.filter((e) => e.s !== id && e.t !== id);
  const healed = [];
  for (const i of ins) {
    const otherWays = edges.some((e) => e.s === i.s);
    for (const o of outs) {
      const otherOrigins = edges.some((e) => e.t === o.t);
      if (otherWays && otherOrigins) continue;
      healed.push({ s: i.s, t: o.t, w: round((i.w * o.w) / total) });
    }
  }
  const nodes = { ...g.nodes };
  delete nodes[id];
  return { nodes, edges: [...edges, ...healed] };
}

// The nodes that connect() accepts as t.
export const targets = (g, s) =>
  [...Object.keys(g.nodes), END].filter(
    (t) => !g.edges.some((e) => e.s === s && e.t === t) && !reaches(g, t, s),
  );

export function connect(g, s, t) {
  if (s === END || t === START) throw new Error("Nothing can come before the start or after the end.");
  if (g.edges.some((e) => e.s === s && e.t === t)) throw new Error("There is such a branch already.");
  if (reaches(g, t, s)) throw new Error("That would make a circle.");
  return { nodes: g.nodes, edges: [...g.edges, { s, t, w: 1 }] };
}

// Takes t, where branches meet, into the one that comes from s. The others now lead to
// where all ways from t meet again.
export function absorb(g, s, t) {
  const next = rejoin(g, t);
  const known = new Set(g.edges.map((e) => `${e.s}>${e.t}`));
  const edges = g.edges.flatMap((e) => {
    if (e.t !== t || e.s === s) return [e];
    return known.has(`${e.s}>${next}`) ? [] : [{ ...e, t: next }];
  });
  return { nodes: g.nodes, edges };
}

// Lets a branch end at another node. The node it led to so far needs a second way in.
export function redirect(g, s, t, to) {
  if (before(g, t).length < 2) throw new Error("Nothing else would lead there any more.");
  const { w } = g.edges.find((e) => e.s === s && e.t === t);
  const { edges } = connect(g, s, to);
  return {
    nodes: g.nodes,
    edges: edges.filter((e) => e.s !== s || e.t !== t).map((e) => (e.s === s && e.t === to ? { ...e, w } : e)),
  };
}

// Removes an edge and everything that can no longer be reached without it.
export function cut(g, s, t) {
  if (after(g, s).length < 2) throw new Error("Nothing would come after that any more.");
  let edges = g.edges.filter((e) => !(e.s === s && e.t === t));
  const nodes = { ...g.nodes };
  for (;;) {
    const lost = Object.keys(nodes).find((id) => !edges.some((e) => e.t === id));
    if (!lost) return { nodes, edges };
    delete nodes[lost];
    edges = edges.filter((e) => e.s !== lost);
  }
}

export const setWeight = (g, s, t, w) => ({
  nodes: g.nodes,
  edges: g.edges.map((e) => (e.s === s && e.t === t ? { ...e, w } : e)),
});

const round = (w) => Math.round(w * 1000) / 1000;

function index(g) {
  const outs = new Map([[START, []], [END, []]]);
  const ins = new Map([[START, []], [END, []]]);
  for (const id of Object.keys(g.nodes)) {
    outs.set(id, []);
    ins.set(id, []);
  }
  for (const e of g.edges) {
    outs.get(e.s).push(e);
    ins.get(e.t).push(e);
  }
  return { outs, ins };
}

// Rows from top to bottom, every node below its predecessors and every branch in
// consecutive rows, and a lane for each node and edge, as in `git log --graph`.
export function layout(g) {
  const { outs, ins } = index(g);
  const missing = new Map([...ins].map(([id, list]) => [id, list.length]));
  const stack = [START];
  const order = [];
  while (stack.length) {
    const id = stack.pop();
    order.push(id);
    for (const e of [...outs.get(id)].reverse()) {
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
    outs.get(id).forEach((e, n) => {
      const i = n === 0 ? own : free(own + 1);
      lanes[i] = e;
      edges.push({ ...e, lane: i });
    });
  }
  return { order, lane, edges, width: lanes.length };
}

export function chances(g, order) {
  const { outs } = index(g);
  const p = new Map(order.map((id) => [id, 0]));
  p.set(START, 1);
  for (const id of order) {
    const total = outs.get(id).reduce((sum, e) => sum + e.w, 0);
    for (const e of outs.get(id)) p.set(e.t, p.get(e.t) + (p.get(id) * e.w) / total);
  }
  return p;
}

// Shortest, longest and average duration in seconds; seconds(id) is that of a node.
export function durations(g, order, seconds) {
  const { outs } = index(g);
  const rest = new Map();
  for (const id of [...order].reverse()) {
    const next = outs.get(id);
    const own = seconds(id);
    if (!next.length) {
      rest.set(id, { min: own, max: own, avg: own });
      continue;
    }
    const total = next.reduce((sum, e) => sum + e.w, 0);
    const of = (key) => next.map((e) => rest.get(e.t)[key]);
    rest.set(id, {
      min: own + Math.min(...of("min")),
      max: own + Math.max(...of("max")),
      avg: own + next.reduce((sum, e) => sum + (rest.get(e.t).avg * e.w) / total, 0),
    });
  }
  return rest.get(START);
}

export function walk(g, random = Math.random) {
  const path = [START];
  while (path.at(-1) !== END) {
    const next = after(g, path.at(-1));
    let r = random() * next.reduce((sum, e) => sum + e.w, 0);
    path.push((next.find((e) => (r -= e.w) < 0) ?? next.at(-1)).t);
  }
  return path;
}
