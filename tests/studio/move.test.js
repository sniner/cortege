// Moving tracks between playlists while saving is slow: nothing may be lost.
import { equal } from "./helpers.js";

const store = new Map();
const timers = new Set();
const later = setTimeout;
let count = 0;
Object.assign(globalThis, {
  localStorage: {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
    removeItem: (k) => store.delete(k),
  },
  // Those of jsc cannot be cancelled.
  setTimeout: (f, ms) => {
    const id = ++count;
    timers.add(id);
    later(() => timers.delete(id) && f(), ms);
    return id;
  },
  clearTimeout: (id) => timers.delete(id),
});
// Node.js has it, jsc has not.
globalThis.crypto ??= { getRandomValues: (a) => a.map(() => Math.random() * 256) };
const sleep = (ms) => new Promise((done) => later(done, ms));

// The service, with two playlists
const lists = new Map();
let slow = 0;
const detail = ({ names, ...rest }) => {
  const way = ["start", ...names, "end"];
  return { ...rest, icon: null, covers: [], part_of: [], playlists: [],
    nodes: names.map((id) => ({ id, track: `x/${id}` })),
    edges: way.slice(1).map((target, i) => ({ source: way[i], target, weight: 1 })),
    tracks: Object.fromEntries(names.map((id) => [id, { id, title: id, artist: [], album: { id: "x", title: "" } }])) };
};
globalThis.fetch = async (path, { method, body } = {}) => {
  const answer = (status, data) => ({ ok: status < 400, status, json: async () => data });
  if (path === "/api/playlists") return answer(200, []);
  const list = lists.get(Number(path.split("/").at(-1)));
  if (method !== "PUT") return answer(200, detail(list));
  await sleep(slow);
  const { changed, nodes } = JSON.parse(body);
  if (changed !== list.changed) return answer(409, { detail: "changed elsewhere" });
  list.names = nodes.map((n) => n.track.slice(2));
  list.changed += 1;
  return answer(200, detail(list));
};

const editor = "../../src/cortege/web/studio/editor/";
const { Draft } = await import(`${editor}draft.js`);
const { inTurn } = await import(`${editor}in-turn.js`);
const { moveTo } = await import(`${editor}move.js`);
const names = (id) => [...lists.get(id).names].sort().join("");

function begin(ms) {
  store.clear();
  lists.set(1, { id: 1, name: "One", changed: 1, names: ["a", "b", "c"] });
  lists.set(2, { id: 2, name: "Two", changed: 1, names: ["y", "z"] });
  slow = ms;
}

// The second track is moved while the first one is still being saved, for longer than it
// takes until unsaved changes are kept in the browser.
begin(500);
let one = await Draft.open(1);
const first = moveTo(one, new Set(["a"]), 2);
await sleep(350);
equal(await moveTo(one, new Set(["b"]), 2), { name: "Two", saved: true }, "the second one");
await first;
await one.save();
equal([names(1), names(2)], ["c", "abyz"], "two tracks one after the other");

// The same track is dragged again before it has gone.
begin(200);
one = await Draft.open(1);
const once = moveTo(one, new Set(["a"]), 2);
const twice = await moveTo(one, new Set(["a"]), 2).catch((e) => e.message);
await once;
await one.save();
equal([names(1), names(2), twice], ["bc", "ayz", "it is no longer in this playlist"], "the same track twice");

// The other playlist is being saved when its new track arrives.
begin(500);
const two = await Draft.open(2);
two.change(two.graph.remove("y"));
const saving = inTurn(() => two.save());
two.keep();
one = await Draft.open(1);
await sleep(350);
await moveTo(one, new Set(["a"]), 2);
await saving;
await one.save();
equal([names(1), names(2)], ["bc", "az"], "a track for a playlist that is being saved");

// A failure does not stop what comes after it.
await inTurn(() => Promise.reject(new Error("no"))).catch(() => {});
equal(await inTurn(() => 1), 1, "after a failure");
