import { equal } from "./helpers.js";
import { END, Graph, START } from "../../src/cortege/web/studio/editor/graph.js";

const edge = (s, t, w = 1) => ({ s, t, w });
// start, a, then b or c, then d
const graph = new Graph({ a: "A", b: "B", c: "C", d: "D" },
  [edge(START, "a"), edge("a", "b"), edge("a", "c"), edge("b", "d"), edge("c", "d"), edge("d", END)]);
equal(graph.layout().order, [START, "a", "b", "c", "d", END], "order");

const wanted = new Set(["b", "d"]);
equal(graph.nearest(wanted, null), "b", "nearest from the start");
equal(graph.nearest(wanted, "b"), "b", "nearest includes the node itself");
equal(graph.next(wanted, "b"), "d", "next");
equal(graph.next(wanted, "d"), "b", "next after the last one");
equal(graph.next(wanted, "b", -1), "d", "before the first one");
equal(graph.next(wanted, null), "b", "next without a node");
equal(graph.next(new Set(), "b") ?? null, null, "nothing wanted");

// Parts of a graph. The letters are the nodes, "a>b:0.5" is an edge.
const make = (text) => {
  const edges = text.split(" ").map((e) => {
    const [, s, t, w = "1"] = e.match(/^(\w+)>(\w+):?(.*)$/);
    return edge(s, t, Number(w || 1));
  });
  const ids = new Set(edges.flatMap((e) => [e.s, e.t]).filter((id) => id !== START && id !== END));
  return new Graph(Object.fromEntries([...ids].map((id) => [id, id.toUpperCase()])), edges);
};
const text = (g) => g.edges.map((e) => `${e.s}>${e.t}${e.w === 1 ? "" : `:${e.w}`}`).sort().join(" ");
const same = (got, wanted, what) => equal(text(got), text(make(wanted)), what);
const set = (letters) => new Set(letters);

// a, b, then c and e or d, then f, g
const list = make("start>a a>b b>c b>d:0.5 c>e e>f d>f f>g g>end");
same(list.part(set("abg")), "start>a a>b b>g g>end", "tracks from the trunk");
same(list.part(set("cde")), "start>c start>d:0.5 c>e e>end d>end", "a whole branching");
same(list.part(set("acdeg")), "start>a a>c a>d:0.5 c>e e>g d>g g>end", "with others around it");
same(list.part(set("bcdef")), "start>b b>c b>d:0.5 c>e e>f d>f f>end", "with both ends");
same(list.part(set("cd")), "start>c c>d d>end", "a part of it is lined up");
same(list.part(set("bce")), "start>b b>c c>e e>end", "a branch alone");
equal(list.fate(set("cde")), { branches: true, lined: false }, "fate of a whole branching");
equal(list.fate(set("cd")), { branches: false, lined: true }, "fate of a part of it");
equal(list.fate(set("bceg")), { branches: false, lined: false }, "fate of a chain");
same(list.without(set("cde")), "start>a a>b b>f f>g g>end", "a branching taken out");
same(list.without(set("abcdefg")), "start>end", "everything taken out");
same(list.without(set("b")), "start>a a>c a>d:0.5 c>e e>f d>f f>g g>end", "the factors after a track stay");
same(list.without(set("c")), "start>a a>b b>e b>d:0.5 e>f d>f f>g g>end", "the factor of a branch stays");

// A way past the branches
const past = make("start>a a>b a>c a>d:0.5 b>d c>d d>end");
same(past.part(set("bc")), "start>b start>c start>end:0.5 b>end c>end", "the way past them goes along");
const one = make("start>a a>b a>c b>c c>end");
same(one.part(set("b")), "start>b b>end", "a single track is only itself");
same(one.part(set("abc")), "start>a a>b a>c b>c c>end", "a track that may be left out, with both ends");
same(one.part(set("ab")), "start>a a>b b>end", "without the end it is a chain");

// One branching in another
const deep = make("start>a a>b b>c b>d c>e d>e e>g a>f f>g g>end");
same(deep.part(set("bcdef")), "start>b start>f b>c b>d c>e d>e e>end f>end", "all of it");
same(deep.part(set("bcde")), "start>b b>c b>d c>e d>e e>end", "the inner one");
equal(deep.fate(set("cdf")), { branches: true, lined: true }, "the inner one and a track of the outer one");

// At a place with branches
const pair = make("start>x x>end start>y y>end");
same(list.insert({ how: "edge", edge: { s: "b", t: "d" } }, pair),
  "start>a a>b b>c b>x:0.25 b>y:0.25 x>d y>d c>e e>f d>f f>g g>end", "it shares the weight of its branch");
same(list.insert({ how: "after", id: "g" }, pair), text(list).replace("g>end", "g>x g>y x>end y>end"), "at the end");

// Edges that fall together
const fan = make("start>s s>x s>y s>t x>t y>t t>end");
const again = fan.without(set("xy")).insert({ how: "branch", id: "s" }, fan.part(set("xy")));
equal([...again.chances()].map(([id, p]) => [id, Math.round(p * 1000)]).sort(),
  [["end", 1000], ["s", 1000], ["start", 1000], ["t", 1000], ["x", 167], ["y", 167]], "a way past beside one that is there");
const wide = make("start>a a>b a>m a>n a>z b>m m>n z>n n>end");
equal(wide.absorb("b", "m").chances().get("z"), 0.25, "absorb leaves the other branches alone");
const rare = make("start>a a>b b>end:0.01 a>end:0.01");
same(rare.without(set("ab")).insert({ how: "after", id: START }, rare.part(set("ab"))),
  "start>a a>b b>end:0.001 a>end:0.01", "no weight becomes 0");
for (const place of [{ how: "after", id: "gone" }, { how: "edge", edge: { s: "a", t: "gone" } }]) {
  let refused = false;
  try {
    list.insert(place, pair);
  } catch {
    refused = true;
  }
  equal(refused, true, "a place that is gone");
}

// Whatever is moved: every node stays on a way from the start to the end, no edge is
// double, nothing is lost, and a branching keeps its chances.
let seed = 11;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pick = (all) => all[Math.floor(random() * all.length)];
function sound(g, what) {
  const { order } = g.layout();
  if (order.length !== g.size + 2) throw new Error(`${what}: not all are reached: ${text(g)}`);
  if (new Set(g.edges.map((e) => `${e.s}>${e.t}`)).size !== g.edges.length) throw new Error(`${what}: double edge: ${text(g)}`);
  for (const id of Object.keys(g.nodes)) {
    if (!g.before(id).length || !g.after(id).length) throw new Error(`${what}: loose end ${id}: ${text(g)}`);
  }
  if (g.edges.some((e) => !(e.w > 0) || e.w > 1)) throw new Error(`${what}: weight: ${text(g)}`);
}
for (let run = 0; run < 2000; run++) {
  let g = Graph.chain(["A"]).renamed(() => "n");
  for (let i = 0; i < 4 + random() * 8; i++) {
    const nodes = Object.keys(g.nodes);
    const place = pick([{ how: "before", id: pick([...nodes, END]) }, { how: "after", id: pick([START, ...nodes]) },
      { how: "beside", id: pick(nodes) }, { how: "branch", id: pick([START, ...nodes]) }]);
    g = g.insert(place, Graph.chain([i]).renamed(() => `n${i}`));
    const e = pick(g.edges);
    if (random() < 0.4) g = g.setWeight(e.s, e.t, Math.ceil(random() * 20) / 20);
    const [s, t] = [pick(nodes), pick(g.targets(START))];
    if (random() < 0.2 && t && g.targets(s).includes(t)) g = g.connect(s, t);
  }
  const ids = new Set(Object.keys(g.nodes).filter(() => random() < 0.6));
  if (!ids.size) continue;
  const [part, rest] = [g.part(ids), g.without(ids)];
  sound(part, "part");
  sound(rest, "rest");
  equal(Object.keys(part.nodes).sort(), [...ids].sort(), "nodes of the part");
  equal(rest.size, g.size - ids.size, "nodes of the rest");
  const left = Object.keys(rest.nodes);
  const whole = rest.insert(left.length ? { how: pick(["before", "after", "beside", "branch"]), id: pick(left) } : { how: "before", id: END }, part);
  sound(whole, "whole");
  equal(whole.size, g.size, "nothing is lost");
  const all = g.part(new Set(Object.keys(g.nodes)));
  const [before, after] = [g.chances(), all.chances()];
  for (const [id, p] of before) if (Math.abs(p - after.get(id)) > 0.01) throw new Error(`chance of ${id}: ${p}, ${after.get(id)}: ${text(g)}`);
}

// Every branch keeps its place, which is that of its lane, when its first node goes.
const ways = (g) => g.after("s").map((e) => e.t).join(" ");
const three = make("start>s s>a a>b b>j s>c c>d d>j s>j j>end");
equal(ways(three.remove("a")), "b c j", "first node of the first branch");
equal(ways(three.remove("c")), "a d j", "first node of the second branch");
equal(ways(three.remove("c").insert({ how: "edge", edge: { s: "s", t: "j" } }, Graph.chain(["C"]).renamed(() => "c"))), "a d c",
  "from the second branch into the empty third one");
const late = make("start>s s>a s>b s>c a>j b>j c>j j>k k>end");
equal(late.redirect("b", "j", "k").after("b")[0].t, "k", "a branch that ends later");
equal(ways(make("start>s s>a s>b s>j a>b b>j j>end").redirect("s", "b", END)), "a end j", "an empty branch that ends later keeps its place");
