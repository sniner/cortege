// The playlist being edited. It stays beside the library while one browses. Tracks sit as
// covers on lines, a branch begins with a circle that shows how often it is chosen.
//
// Changes are kept in the browser until they are saved, because a channel that plays the
// playlist takes over the saved version at once.

import { $, count, cover, duration, el, get, remember, send, toast, tracks, tracksOf } from "./common.js";
import * as G from "./graph.js";

const { START, END } = G;
const COLORS = ["#4a7fb5", "#c0713a", "#5b9a5b", "#a35c9e", "#b59a2e", "#3f9c97", "#b84f5c", "#7b74c4"];
const ROW = 42;
const GAP = 20;
const FORK = 34;
const LANE = 42;
// A line that goes on and one that leaves it to the right.
const BRANCH = "M4.5 2v10M4.5 3.5c0 4.5 5 3 5 8.5";
// Its counterpart: a line that joins another one from the right.
const JOIN = "M4.5 2v10M9.5 2c0 5.5-5 4-5 8.5";

let list = null; // the open playlist: { id, name, changed, saved }
let state = { graph: null, undo: [], redo: [] };
let selected = null;
let path = null; // the nodes of a round chosen by chance
let places = []; // drop targets of the current drawing
let linking = null; // the node after which a new branch is to start
let moving = null; // the last edge of a branch whose end is being moved
let factoring = null; // the branch whose factor is being set: { s, t, before }
let playing = null; // the node that is on air
let channels = [];

const svg = (tag, attributes) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
};

function symbol(d) {
  const node = svg("svg", { viewBox: "0 0 14 14" });
  node.append(svg("path", { d }));
  return node;
}

/** Make an element with a style. Set through the DOM, as the policy of the page demands. */
function box(tag, className, style, ...children) {
  const node = el(tag, { class: className }, ...children);
  for (const [name, value] of Object.entries(style)) node.style.setProperty(name, value);
  return node;
}

// Opening, saving and keeping drafts

const draftName = (id) => `draft-${id}`;
const content = () => JSON.stringify([list.name, state.graph]);
const dirty = () => content() !== list.saved;

function fromService(detail) {
  for (const track of Object.values(detail.tracks)) remember(track);
  return {
    nodes: Object.fromEntries(detail.nodes.map((n) => [n.id, n.track])),
    edges: detail.edges.map((e) => ({ s: e.source, t: e.target, w: e.weight })),
  };
}

export async function open(id) {
  keepNow();
  const detail = await get(`/api/playlists/${id}`);
  const graph = fromService(detail);
  const saved = JSON.stringify([detail.name, graph]);
  let draft = null;
  try {
    draft = JSON.parse(localStorage.getItem(draftName(id)));
  } catch {
    localStorage.removeItem(draftName(id));
  }
  for (const track of draft?.tracks ?? []) remember(track);
  list = { id, name: draft?.name ?? detail.name, changed: draft?.changed ?? detail.changed, saved };
  state = { graph: draft?.graph ?? graph, undo: [], redo: [] };
  selected = null;
  settle();
  $("#conflict").hidden = list.changed === detail.changed;
  localStorage.setItem("desk", id);
  $("#desk-name").value = list.name;
  view(true);
  draw();
  $("#graph").scrollTop = 0;
  watch();
}

function keep() {
  clearTimeout(keep.timer);
  keep.timer = setTimeout(keepNow, 300);
}

function keepNow() {
  clearTimeout(keep.timer);
  if (!list) return;
  try {
    if (!dirty()) return localStorage.removeItem(draftName(list.id));
    const used = new Set(Object.values(state.graph.nodes));
    const known = [...used].map((ref) => tracks.get(ref)).filter(Boolean);
    const { name, changed } = list;
    localStorage.setItem(draftName(list.id), JSON.stringify({ name, changed, graph: state.graph, tracks: known }));
  } catch {
    toast("The browser cannot keep the unsaved changes, save them soon.");
  }
}

async function save() {
  if (!list || !dirty()) return;
  const { id, name, changed } = list;
  const { graph } = state;
  const body = {
    name,
    changed,
    nodes: Object.entries(graph.nodes).map(([node, track]) => ({ id: node, track })),
    edges: graph.edges.map((e) => ({ source: e.s, target: e.t, weight: e.w })),
  };
  $("#save").disabled = true;
  try {
    const detail = await send("PUT", `/api/playlists/${id}`, body);
    if (list?.id !== id) return localStorage.removeItem(draftName(id));
    list.changed = detail.changed;
    list.saved = JSON.stringify([detail.name, graph]);
    if (list.name === name) list.name = $("#desk-name").value = detail.name;
    $("#conflict").hidden = true;
    toast(playing ? "Saved. The channel goes on with it after the current track." : "Saved.");
  } catch (e) {
    if (e.status === 409 && e.message.includes("elsewhere")) $("#conflict").hidden = false;
    else toast(`Not saved: ${e.message}.`);
  }
  keep();
  draw();
}

$("#keep").onclick = async () => {
  list.changed = (await get(`/api/playlists/${list.id}`)).changed;
  // Mine may be equal to the version before, but not to the one that is stored now.
  list.saved = "";
  save();
};
$("#discard").onclick = () => {
  const { id } = list;
  list = null; // or open() would keep the draft
  localStorage.removeItem(draftName(id));
  open(id);
};

export function forget(id) {
  localStorage.removeItem(draftName(id));
  if (list?.id === id) close();
}

function close() {
  list = null;
  settle();
  localStorage.removeItem("desk");
  view(false);
}

function view(on) {
  $("#desk").hidden = !on || !list;
  document.body.classList.toggle("with-desk", !$("#desk").hidden);
  $("#desk-toggle").hidden = !list;
  $("#desk-toggle").setAttribute("aria-pressed", String(!$("#desk").hidden));
}

// Changing

/** End whatever was being chosen. */
function settle() {
  path = factoring = linking = moving = null;
  toast(null);
}

function change(graph) {
  state = { graph, undo: [...state.undo.slice(-99), state.graph], redo: [] };
  settle();
  draw();
}

function attempt(action) {
  try {
    change(action());
  } catch (error) {
    toast(error.message);
  }
}

const newId = () => [...crypto.getRandomValues(new Uint8Array(6))].map((b) => b.toString(16).padStart(2, "0")).join("");
const track = (id) => tracks.get(state.graph.nodes[id]);
const seconds = (id) => track(id)?.duration ?? 0;
const label = (id) => (id === START ? "Start" : id === END ? "End" : track(id)?.title ?? "Unknown track");
const percent = (p) => (p > 0 && p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);

function insert(place, refs) {
  if (!refs.length) return toast("There is no track that can be added.");
  attempt(() => {
    const { graph, last } = G.insert(state.graph, place, refs, newId);
    selected = last;
    return graph;
  });
  reveal(selected);
}

function reveal(id) {
  document.querySelector(`#rows .row[data-id="${id}"]`)?.scrollIntoView({ block: "nearest" });
}

async function add(refs) {
  if (!list) return toast("Open a playlist first, under Playlists.");
  if (linking) return insert({ how: "branch", id: linking }, refs);
  const after = state.graph.nodes[selected] !== undefined ? selected : null;
  const where = after ? `after ${label(after)}` : "at the end";
  insert(after ? { how: "after", id: after } : { how: "before", id: END }, refs);
  toast(`${refs.length === 1 ? label(selected) : count(refs.length, "track")} added ${where}.`);
}

async function albumRefs(id) {
  return tracksOf(await get(`/api/albums/${encodeURIComponent(id)}`)).map(remember);
}

// Drawing

function draw() {
  if (!list) return;
  const g = state.graph;
  keep();
  const { order, lane, edges, width } = G.layout(g);
  const chance = G.chances(g, order);
  const left = `${width * LANE + 4}px`;
  const x = (l) => l * LANE + 21;
  const color = (l) => COLORS[l % COLORS.length];
  const onPath = new Set(path ?? []);
  const from = linking ?? moving?.s;
  const targets = from && new Set(G.targets(g, from));
  const dim = (id) => (targets ? id !== from && !targets.has(id) : !!path && !onPath.has(id));
  const steps = new Set(path?.slice(1).map((id, i) => `${path[i]}>${id}`) ?? []);
  const rows = document.createDocumentFragment();
  const y = new Map();
  const forks = new Map();
  const forkPlaces = []; // lie between the rows, so they are looked at first
  const rowPlaces = [];
  const outs = Map.groupBy(edges, (e) => e.s);
  let top = 0;

  for (const id of order) {
    const middle = top + ROW / 2;
    y.set(id, middle);
    const own = color(lane.get(id));
    const at = { left: `${x(lane.get(id))}px`, "--c": own };
    const row = rowOf(id, { top: `${top}px`, left, "--c": own }, chance.get(id));
    row.classList.toggle("off", dim(id));
    row.classList.toggle("target", !!targets?.has(id));
    rows.append(row);
    rowPlaces.push({ kind: "row", id, element: row });

    const mark = id === START || id === END;
    const node = mark ? box("div", "end", { ...at, top: `${middle}px` }) : tile(id, { ...at, top: `${middle}px` });
    node.classList.toggle("off", dim(id));
    rows.append(node);
    if (id !== END) {
      const out = box("div", id === linking ? "out on" : "out", { ...at, top: `${top + ROW + GAP / 2 - 1}px` }, symbol(BRANCH));
      out.dataset.out = id;
      out.title = "New branch: drop a track here, or click and choose one";
      rows.append(out);
      forkPlaces.push({ kind: "out", id, element: out });
    }
    top += ROW;

    const ways = outs.get(id) ?? [];
    if (ways.length > 1) {
      top += GAP;
      forks.set(id, top + FORK / 2);
      const total = ways.reduce((sum, e) => sum + e.w, 0);
      const shares = box("div", "shares", { top: `${top}px`, left });
      for (const e of ways) {
        const off = !!path && !steps.has(`${e.s}>${e.t}`);
        const style = { "--c": color(e.lane), "--p": `${(e.w / total) * 100}%` };
        const pie = box("button", "pie", { ...style, top: `${top + FORK / 2}px`, left: `${x(e.lane)}px` });
        const text = box("button", "share", style, percent(e.w / total));
        pie.title = text.title = `${percent(e.w / total)} for ${label(e.t)}, factor ${e.w}`;
        pie.setAttribute("aria-label", pie.title);
        pie.classList.toggle("open", factoring?.s === e.s && factoring.t === e.t);
        for (const button of [pie, text]) {
          button.classList.toggle("off", off);
          button.onclick = () => edit(e);
          rowPlaces.push({ kind: "edge", edge: e, element: button });
        }
        shares.append(text);
        rows.append(pie);
      }
      rows.append(shares);
      top += FORK;
    }
    top += GAP;
  }

  const lines = edges.map((e) => {
    const [x1, y1, x2, y2] = [x(lane.get(e.s)), y.get(e.s), x(lane.get(e.t)), y.get(e.t)];
    const xl = x(e.lane);
    const below = forks.get(e.s) ?? y1 + (ROW + GAP) / 2 + 4; // where the edge has reached its lane
    const mid = (y1 + below) / 2;
    const d = `M${x1} ${y1}`
      + (xl === x1 ? "" : `C${x1} ${mid + 10} ${xl} ${mid} ${xl} ${below}`)
      + (xl === x2
        ? `L${x2} ${y2}`
        : `L${xl} ${y2 - 8}C${xl} ${y2 + 6} ${xl - 12} ${y2 + 4} ${x2} ${y2 + 4}`);
    if (xl !== x2) {
      const on = moving?.s === e.s && moving.t === e.t;
      const end = box("div", on ? "out join on" : "out join", { left: `${xl}px`, top: `${y2 - 5}px`, "--c": color(e.lane) }, symbol(JOIN));
      end.title = "End of the branch: drag it to another track, or click it and then the track";
      Object.assign(end.dataset, { s: e.s, t: e.t });
      rows.append(end);
    }
    const line = svg("path", { d, stroke: color(e.lane) });
    if (path && !steps.has(`${e.s}>${e.t}`)) line.setAttribute("class", "off");
    return line;
  });
  $("#lines").replaceChildren(...lines);
  $("#rows").replaceChildren(rows);
  places = [...forkPlaces, ...rowPlaces];
  $("#canvas").style.height = `${top}px`;
  status(g, order);
  panel();
}

function rowOf(id, style, chance) {
  const mark = id === START || id === END;
  const row = box("div", mark ? "row mark" : "row", style);
  row.dataset.id = id;
  row.classList.toggle("selected", id === selected);
  row.classList.toggle("air", id === playing);
  const t = track(id);
  const text = el("div", { class: "text" }, label(id));
  if (t) {
    text.append(" ", el("span", { class: "dim" }, t.artist.join(", ")));
    row.title = `${t.title}\n${t.artist.join(", ")}\n${t.album.title}`;
  }
  if (t?.missing) row.classList.add("missing");
  row.append(text);
  if (id === playing) row.append(el("span", { class: "on-air" }, "on air"));
  if (t?.missing) row.append(el("span", { class: "num" }, "missing"));
  if (chance < 0.9995) row.append(el("span", { class: "num" }, percent(chance)));
  if (mark) return row;
  row.append(el("span", { class: "num" }, duration(t?.duration)));
  if (t) row.append(el("button", { type: "button", class: "small", "data-preview": state.graph.nodes[id], "aria-label": `Listen to ${t.title}` }, "▶\ufe0e"));
  if (id === selected) row.append(el("button", { type: "button", class: "small", "data-remove": id, "aria-label": `Remove ${label(id)}` }, "×"));
  return row;
}

function tile(id, style) {
  const t = track(id);
  const node = t ? cover(t.album, 96) : el("span", { class: "cover" }, "?");
  for (const [name, value] of Object.entries(style)) node.style.setProperty(name, value);
  node.dataset.id = id;
  return node;
}

function status(g, order) {
  const all = Object.keys(g.nodes).length;
  const d = G.durations(g, order, seconds);
  const range = duration(d.min) === duration(d.max) ? "" : ` (${duration(d.min)} to ${duration(d.max)})`;
  $("#stats").textContent = path
    ? `One round: ${path.length - 2} of ${count(all, "track")}, ${duration(path.reduce((s, id) => s + seconds(id), 0))}`
    : all ? `${count(all, "track")}, ${range ? "on average " : ""}${duration(d.avg)}${range}`
      : "Empty. Drag tracks or albums from the library here, or use their + button.";
  $("#undo").disabled = !state.undo.length;
  $("#redo").disabled = !state.redo.length;
  $("#roll").disabled = !all;
  $("#unroll").hidden = !path;
  $("#save").disabled = !dirty();
  $("#desk-toggle").textContent = `${dirty() ? "• " : ""}${list.name}`;
  $("#desk-toggle").title = dirty() ? "Not saved yet" : "Show or hide the playlist";
}

// The factor of a branch

function edit(e) {
  const same = factoring?.s === e.s && factoring.t === e.t;
  factoring = same ? null : { s: e.s, t: e.t, before: state.graph };
  draw();
}

// Places the panel at its circle; the panel itself survives a redraw, so that the
// slider can be dragged while the circles follow.
function panel() {
  const e = factoring && state.graph.edges.find((e) => e.s === factoring.s && e.t === factoring.t);
  const pie = document.querySelector(".pie.open");
  $("#factor").hidden = !e || !pie;
  if (!e || !pie) return (factoring = null);
  const total = G.after(state.graph, e.s).reduce((sum, e) => sum + e.w, 0);
  const style = $("#factor").style;
  style.top = `${parseFloat(pie.style.top) + 20}px`;
  style.left = `${Math.max(0, Math.min(parseFloat(pie.style.left) - 16, $("#canvas").offsetWidth - 330))}px`;
  style.setProperty("--c", pie.style.getPropertyValue("--c"));
  $("#target").textContent = `→ ${label(e.t)}`;
  $("#slider").value = e.w;
  if (document.activeElement !== $("#exact")) $("#exact").value = e.w;
  $("#percent").textContent = percent(e.w / total);
}

function factor(w, done) {
  if (!factoring) return;
  if (w >= 0.01 && w <= 1) {
    state.graph = G.setWeight(state.graph, factoring.s, factoring.t, w);
    path = null;
  } else if (done) toast("The factor has to be between 0.01 and 1.");
  if (done && state.graph !== factoring.before) {
    state = { ...state, undo: [...state.undo.slice(-99), factoring.before], redo: [] };
    factoring.before = state.graph;
  }
  draw();
}
$("#slider").oninput = () => factor($("#slider").valueAsNumber, false);
$("#slider").onchange = () => factor($("#slider").valueAsNumber, true);
$("#exact").onchange = () => {
  $("#exact").blur();
  factor($("#exact").valueAsNumber, true);
};
$("#cut").onclick = () => {
  const { s, t } = factoring;
  attempt(() => G.cut(state.graph, s, t));
};

// Dragging, with pointer events so that it works with a finger as well

let drag = null;
let dragged = false; // the click at the end of a drag must not follow a link

function place(px, py) {
  const area = $("#graph").getBoundingClientRect();
  if (px < area.left || px > area.right || py < area.top || py > area.bottom) return null;
  for (const p of places) {
    const r = p.element.getBoundingClientRect();
    if (p.kind === "out") {
      const near = Math.abs(px - (r.left + r.right) / 2) < 16 && Math.abs(py - (r.top + r.bottom) / 2) < 12;
      if (near && !drag.from && !drag.end && p.id !== drag.id) return { ...p, how: "branch" };
      continue;
    }
    if (py < r.top - GAP / 2 || py > r.bottom + GAP / 2 || px > r.right + 40) continue;
    if (p.kind === "edge" && (px < r.left - 10 || px > r.right + 10)) continue;
    if (drag.from) return p.kind === "row" && p.id !== drag.from ? { ...p, how: "connect" } : null;
    if (drag.end) return p.kind === "row" && p.id !== drag.end.t ? { ...p, how: "redirect" } : null;
    if (p.kind === "edge") {
      const touches = p.edge.s === drag.id || p.edge.t === drag.id;
      if (p.edge.t === drag.id && G.before(state.graph, drag.id).length > 1) return { ...p, how: "absorb" };
      return touches ? null : { ...p, how: "edge" };
    }
    if (p.id === drag.id) return null;
    if (p.id === START) return { ...p, how: "after" };
    if (p.id === END) return { ...p, how: "before" };
    if (px > r.left + r.width * 0.67) return { ...p, how: "beside" };
    return { ...p, how: py < r.top + r.height / 2 ? "before" : "after" };
  }
  // Below the last row: at the end.
  const end = places.find((p) => p.id === END && p.kind === "row");
  const below = end && py > end.element.getBoundingClientRect().bottom;
  return below && !drag.from && !drag.end ? { ...end, how: "before" } : null;
}

const HINTS = {
  before: (p) => (p.id === END ? "at the end" : `before ${label(p.id)}`),
  after: (p) => (p.id === START ? "at the beginning" : `after ${label(p.id)}`),
  beside: (p) => `as an alternative to ${label(p.id)}`,
  absorb: () => "only in this branch",
  edge: (p) => `at the beginning of the branch to ${label(p.edge.t)}`,
  branch: (p) => `new branch after ${label(p.id)}`,
  redirect: (p) => `ends at ${label(p.id)}`,
  connect: (p) => `new branch to ${label(p.id)}`,
};

function hover(target) {
  drag.target?.element.classList.remove(`drop-${drag.target.how}`);
  target?.element.classList.add(`drop-${target.how}`);
  drag.target = target;
  $("#ghost").replaceChildren(drag.text, el("b", {}, target ? HINTS[target.how](target) : "not here"));
}

async function drop({ id, ref, album, target, from, end }) {
  if (!target) return;
  if (from) return attempt(() => G.connect(state.graph, from, target.id));
  if (end) return attempt(() => G.redirect(state.graph, end.s, end.t, target.id));
  if (target.how === "absorb") return attempt(() => G.absorb(state.graph, target.edge.s, id));
  if (id) {
    return attempt(() => {
      const moved = state.graph.nodes[id];
      selected = id;
      return G.insert(G.remove(state.graph, id), target, [moved], () => id).graph;
    });
  }
  try {
    insert(target, ref ? [ref] : await albumRefs(album));
  } catch (e) {
    toast(`The album could not be loaded (${e.message}).`);
  }
}

function press(event) {
  if (event.button || !list || event.target.closest("input, button, select, #factor, summary")) return;
  const inside = event.target.closest("#graph");
  const to = inside && event.target.closest("[data-id]")?.dataset.id;
  if (inside && factoring) {
    factoring = null;
    draw();
  }
  if (inside && linking) {
    const from = linking;
    link(null);
    if (to && to !== from) attempt(() => G.connect(state.graph, from, to));
    return;
  }
  if (inside && moving) {
    const { s, t } = moving;
    move(null);
    if (to && to !== t) attempt(() => G.redirect(state.graph, s, t, to));
    return;
  }
  const start = { x: event.clientX, y: event.clientY };
  if (!inside) {
    // A finger scrolls the page there; it can use the + button instead.
    if (event.pointerType === "touch" || $("#desk").hidden) return;
    const { ref } = event.target.closest("[data-ref]")?.dataset ?? {};
    const { album } = event.target.closest("[data-album]")?.dataset ?? {};
    if (ref) drag = { ...start, ref, text: tracks.get(ref).title };
    else if (album) drag = { ...start, album, text: "The whole album" };
    return;
  }
  const end = event.target.closest(".join");
  const out = event.target.closest(".out");
  if (end) {
    const { s, t } = end.dataset;
    drag = { ...start, end: { s, t }, text: `Branch after ${label(s)}` };
  } else if (out) {
    drag = { ...start, from: out.dataset.out, text: `After ${label(out.dataset.out)}` };
  } else if (to && to !== START && to !== END) {
    if (event.pointerType === "touch" && !event.target.closest(".cover")) {
      selected = to;
      return draw();
    }
    drag = { ...start, id: to, text: label(to) };
  } else if (selected) {
    selected = null;
    draw();
  }
}

document.addEventListener("pointerdown", (event) => {
  dragged = false;
  press(event);
});
document.addEventListener("dragstart", (event) => {
  if (!$("#desk").hidden && event.target.closest?.("[data-ref], [data-album], #graph")) event.preventDefault();
});
document.addEventListener("click", (event) => {
  if (!dragged) return;
  dragged = false;
  event.preventDefault();
  event.stopPropagation();
}, true);

document.addEventListener("pointermove", (event) => {
  if (!drag) return;
  if (!drag.active) {
    if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 6) return;
    drag.active = true;
    document.body.classList.add("dragging");
    $("#ghost").hidden = false;
  }
  event.preventDefault();
  drag.at = [event.clientX, event.clientY];
  const right = event.clientX > innerWidth - 300;
  $("#ghost").style.translate = right
    ? `calc(${event.clientX - 14}px - 100%) ${event.clientY + 10}px`
    : `${event.clientX + 14}px ${event.clientY + 10}px`;
  hover(place(...drag.at));
});

// Scrolls while a track is held near the upper or lower edge.
setInterval(() => {
  if (!drag?.active) return;
  const area = $("#graph").getBoundingClientRect();
  const [px, py] = drag.at;
  if (px < area.left || px > area.right) return;
  const by = py < area.top + 50 ? -14 : py > area.bottom - 50 ? 14 : 0;
  if (!by) return;
  $("#graph").scrollTop += by;
  hover(place(px, py));
}, 16);

function release(event) {
  if (!drag) return;
  const done = drag;
  $("#ghost").hidden = true;
  document.body.classList.remove("dragging");
  if (done.active) hover(done.target ?? null);
  done.target?.element.classList.remove(`drop-${done.target.how}`);
  drag = null;
  if (done.active) {
    dragged = true;
    if (event.type === "pointerup") drop(done);
  } else if (done.from) {
    link(done.from);
  } else if (done.end) {
    move(done.end);
  } else if (done.id) {
    selected = done.id;
    draw();
  }
}
document.addEventListener("pointerup", release);
document.addEventListener("pointercancel", release);

/** Start a branch by two clicks, which also works without dragging. */
function link(from) {
  linking = from;
  path = null;
  draw();
  toast(from && `New branch after ${label(from)}: choose a track with +, or click the track of the playlist it leads to. Esc cancels.`, true);
}

/** Move the end of a branch by two clicks. */
function move(edge) {
  moving = edge;
  path = null;
  draw();
  toast(edge && "Click the track at which the branch is to end. Esc cancels.", true);
}

// On air

async function watch() {
  clearTimeout(watch.timer);
  watch.timer = setTimeout(watch, 10_000);
  if (!list) return;
  const { id } = list;
  try {
    channels = await get("/api/channels");
  } catch {
    return;
  }
  if (list?.id !== id) return;
  const mine = channels.filter((c) => c.playlist === id);
  $("#air").replaceChildren(
    new Option(mine.length ? `On air: ${mine.map((c) => c.name).join(", ")}` : "Put on air …", ""),
    ...channels.filter((c) => c.playlist !== id).map((c) => new Option(`Play on ${c.name}`, c.id)),
    new Option("New channel with this name", "+"));
  const now = mine[0]?.now?.node ?? null;
  if (now !== playing) {
    playing = now;
    if (!drag && !factoring) draw();
  }
}

$("#air").onchange = async (event) => {
  const choice = event.target.value;
  event.target.value = "";
  const channel = channels.find((c) => c.id === choice);
  try {
    if (choice === "+") await send("POST", "/api/channels", { name: list.name, playlist: list.id });
    else if (channel) await send("PUT", `/api/channels/${channel.id}`, { name: channel.name, playlist: list.id });
    toast(dirty() ? "On air with the version that was saved last." : "On air within a few seconds.");
  } catch (e) {
    toast(`Not changed: ${e.message}.`);
  }
  // The radio takes over changes every five seconds.
  clearTimeout(watch.timer);
  watch.timer = setTimeout(watch, 6000);
};

// Commands

function step(from, to) {
  if (!state[from].length) return;
  const graph = state[from].at(-1);
  state = { ...state, graph, [from]: state[from].slice(0, -1), [to]: [...state[to], state.graph] };
  settle();
  draw();
}

function remove(id) {
  selected = null;
  change(G.remove(state.graph, id));
}

$("#undo").onclick = () => step("undo", "redo");
$("#redo").onclick = () => step("redo", "undo");
$("#save").onclick = save;
$("#desk-close").onclick = () => {
  if (dirty()) toast("The unsaved changes are kept in this browser.");
  keepNow();
  close();
};
$("#desk-toggle").onclick = () => view($("#desk").hidden);
$("#desk-name").oninput = (event) => {
  list.name = event.target.value;
  draw();
};
$("#roll").onclick = () => {
  settle();
  path = G.walk(state.graph);
  draw();
};
$("#unroll").onclick = () => {
  path = null;
  draw();
};
document.addEventListener("click", async (event) => {
  const { dataset } = event.target.closest("[data-add], [data-add-album], [data-remove]") ?? {};
  if (!dataset) return;
  if (dataset.remove) return remove(dataset.remove);
  try {
    add(dataset.add ? [dataset.add] : await albumRefs(dataset.addAlbum));
  } catch (e) {
    toast(`The album could not be loaded (${e.message}).`);
  }
});

document.addEventListener("keydown", (event) => {
  if (!list || $("#desk").hidden) return;
  const command = event.metaKey || event.ctrlKey;
  if (command && event.key.toLowerCase() === "s") {
    event.preventDefault();
    return save();
  }
  if (event.key === "Escape") {
    if (linking) return link(null);
    if (moving) return move(null);
    if (factoring) {
      factoring = null;
      return draw();
    }
  }
  if (event.target.matches("input, select")) return;
  if (command && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) step("redo", "undo");
    else step("undo", "redo");
  } else if ((event.key === "Delete" || event.key === "Backspace") && state.graph.nodes[selected] !== undefined) {
    event.preventDefault();
    remove(selected);
  }
});

addEventListener("pagehide", keepNow);

export async function start() {
  const id = localStorage.getItem("desk");
  if (!id) return;
  try {
    await open(Number(id));
  } catch {
    localStorage.removeItem("desk");
  }
}
