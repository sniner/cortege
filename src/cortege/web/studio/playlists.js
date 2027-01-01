// All playlists: make them, copy them, open them, put them on air and delete them. Those
// that are part of another one are not shown by themselves, but in the card of that one.

import { $, count, deleting, duration, el, get, send, toast } from "./common.js";
import { desk } from "./editor/desk.js";
import { Draft } from "./editor/draft.js";
import { importing } from "./import.js";
import { Playlist, find, remember } from "./items.js";
import { OnAirSwitch, air } from "./on-air-switch.js";
import { symbol } from "./svg.js";

const UNFOLDED = "unfolded"; // in the storage of the browser

/** The playlists whose parts are shown, each with those around it, as "1/5". */
const unfolded = new Set(stored());

function stored() {
  try {
    return JSON.parse(localStorage.getItem(UNFOLDED)) ?? [];
  } catch {
    return [];
  }
}

export async function show() {
  document.title = "Playlists · cortege";
  const page = $("#playlists");
  let lists;
  try {
    lists = await get("/api/playlists");
  } catch (e) {
    page.replaceChildren(el("p", {}, `The playlists could not be loaded (${e.message}).`));
    return;
  }
  const all = new Map(lists.map((p) => [p.id, p]));
  const inside = new Set(lists.flatMap((p) => p.contains));
  const read = el("button", { type: "button", title: "Bring back playlists from an exported file" }, "Import");
  read.addEventListener("click", () => importing(refresh));
  page.replaceChildren(
    el("div", { class: "above" },
      adding("New playlist", async (name) => {
        const { id } = await send("POST", "/api/playlists", { name });
        await desk.open(id);
        location.hash = "#/library";
      }),
      read, lists.length ? exporting(null, lists.map((p) => p.id)) : null),
    el("ul", { class: "manage" }, ...lists.filter((p) => !inside.has(p.id)).map((p) => playlist(p, all))));
  mark();
}

const refresh = () => $("#playlists").hidden || show();
desk.addEventListener("saved", refresh);
air.addEventListener("change", refresh);

async function attempt(action) {
  try {
    await action();
  } catch (e) {
    toast(`${e.message.charAt(0).toUpperCase()}${e.message.slice(1)}.`);
  }
  if (!$("#playlists").hidden) await show();
}

function adding(label, add) {
  const name = el("input", { name: "name", placeholder: label, "aria-label": label, required: "", maxlength: 80, autocomplete: "off" });
  const form = el("form", { class: "adding" }, name, el("button", { type: "submit" }, "Create"));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (name.value.trim()) attempt(() => add(name.value));
  });
  return form;
}

const COPY = "M5.5 5.5h8v8h-8zM3 10.5h-.5v-8h8V3";
const SAVE = "M8 2.5v7.5M5 7l3 3 3-3M2.5 10.5v3h11v-3";
const BIN = "M2.5 4.5h11M6 4.5v-2h4v2M4 4.5l.6 9h6.8l.6-9M6.7 7v4M9.3 7v4";

/** The copy is opened, as it is made to be changed. */
function duplicating({ id, name }) {
  const button = el("button", { type: "button", class: "symbol", title: "Duplicate", "aria-label": `Duplicate ${name}` }, symbol(COPY, 16));
  button.addEventListener("click", async () => {
    let copy;
    button.disabled = true;
    await attempt(async () => {
      copy = await send("POST", `/api/playlists/${id}/copy`);
      await desk.open(copy.id);
      toast(`${copy.name} is open now.${Draft.isKept(id) ? ` The unsaved changes of ${name} are not in it.` : ""}`);
    });
    if (copy) document.querySelector(`[data-playlist="${copy.id}"]`)?.scrollIntoView({ block: "center" });
  });
  return button;
}

/** Download a playlist with those in it, or all if p is null. ids are those in the file. */
function exporting(p, ids) {
  const title = p ? "Export to a file" : "Save all playlists in a file";
  const link = el("a", { class: p ? "symbol" : "button", href: `/api/playlists/export${p ? `?id=${p.id}` : ""}`, download: "", title,
    "aria-label": p && `Export ${p.name} to a file` }, p ? symbol(SAVE, 16) : "Export all");
  link.addEventListener("click", () => {
    if (ids.some(Draft.isKept)) toast("Changes that are not saved yet are not in the file.");
  });
  return link;
}

const facts = (p) => [count(p.tracks, "track"), p.tracks ? `about ${duration(p.duration)}` : null].filter(Boolean).join(" · ");

const nameButton = (p) => el("button", { type: "button", class: "name" }, p.name);

/** Open the playlist with a click on its card or row, but not on what else is in there. */
function opening(node, id, trail = []) {
  node.addEventListener("click", (e) => {
    if (e.target.closest("li") !== node || e.target.closest("button:not(.name), a, .switch") || e.target.matches(".parts")) return;
    attempt(() => desk.open(id, trail));
  });
  return node;
}

/** The playlists in p, and the button that shows them. trail has those around p. */
function parts(p, all, trail) {
  if (!p.contains.length) return [null, null];
  const way = [...trail, { id: p.id, name: p.name }];
  const key = way.map(({ id }) => id).join("/");
  const rows = el("ol", { class: "parts" }, ...p.contains.map((id) => part(all.get(id), all, way)));
  const onAir = p.parts.filter((id) => id !== p.id && all.get(id)?.on_air).length;
  const fold = el("button", { type: "button", class: "fold" }, count(p.contains.length, "playlist"),
    onAir ? el("span", { class: "live" }, ` · ${onAir} on air`) : null);
  const draw = () => {
    rows.hidden = !unfolded.has(key);
    fold.setAttribute("aria-expanded", String(!rows.hidden));
  };
  fold.addEventListener("click", () => {
    if (!unfolded.delete(key)) unfolded.add(key);
    localStorage.setItem(UNFOLDED, JSON.stringify([...unfolded]));
    draw();
    mark();
  });
  draw();
  return [fold, rows];
}

/** A playlist in the card of the one it is part of. */
function part(p, all, trail) {
  const item = new Playlist(p);
  const [fold, rows] = parts(p, all, trail);
  return opening(el("li", { "data-ref": remember(item), "data-playlist": p.id }, item.picture(),
    el("div", { class: "text" }, nameButton(p), p.on_air ? el("span", { class: "live" }, "On air") : null,
      el("span", { class: "dim" }, facts(p)), fold),
    duplicating(p), rows), p.id, trail);
}

function playlist(p, all) {
  const item = new Playlist(p);
  const ref = remember(item);
  const [fold, rows] = parts(p, all, []);
  const onAir = new OnAirSwitch();
  onAir.show({ id: p.id, name: p.name, on: p.on_air });
  return opening(el("li", { "data-ref": ref, "data-playlist": p.id }, item.picture(),
    el("div", { class: "head" }, nameButton(p), el("span", { class: "dim" }, facts(p))),
    el("div", { class: "foot" }, fold, el("div", { class: "actions" },
      duplicating(p),
      exporting(p, p.parts),
      deleting(p.name, () => attempt(async () => {
        await send("DELETE", `/api/playlists/${p.id}`);
        desk.forget(p.id);
      }), symbol(BIN, 16)),
      onAir.element)),
    rows), p.id);
}

/** Mark the playlist that is open, or the card it is folded into, and tell which ones can be
 * dragged into the open one. */
function mark() {
  const { draft } = desk;
  for (const card of document.querySelectorAll(".manage li")) {
    const selected = Number(card.dataset.playlist) === draft?.id;
    const folded = card.querySelector(`:scope > .parts[hidden] [data-playlist="${draft?.id}"]`);
    card.classList.toggle("selected", selected || folded !== null);
    card.querySelector(".name").setAttribute("aria-pressed", String(selected));
    const fits = draft && !find(card.dataset.ref).contains(draft.id);
    card.title = fits ? `Click to open it, or drag it into ${draft.name} to make it a part of that` : "Click to open it";
  }
}
desk.addEventListener("changed", mark);
