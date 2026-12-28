// All playlists: make them, copy them, open them, put them on air and delete them.

import { $, count, duration, el, get, send, toast } from "./common.js";
import { desk } from "./editor/desk.js";
import { Draft } from "./editor/draft.js";
import { Playlist, find, remember } from "./items.js";
import { OnAirSwitch, air } from "./on-air-switch.js";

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
  page.replaceChildren(
    adding("New playlist", async (name) => {
      const { id } = await send("POST", "/api/playlists", { name });
      await desk.open(id);
      location.hash = "#/library";
    }),
    el("ul", { class: "manage" }, ...lists.map(playlist)));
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

/** The copy is opened, as it is made to be changed. */
function duplicating({ id, name }) {
  const button = el("button", { type: "button", "aria-label": `Duplicate ${name}` }, "Duplicate");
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

/** The first click asks, the second one deletes. */
function deleting(name, remove) {
  const button = el("button", { type: "button", "aria-label": `Delete ${name}` }, "Delete");
  let sure = false;
  button.addEventListener("click", () => {
    if (sure) return attempt(remove);
    sure = true;
    button.textContent = "Really delete?";
    button.classList.add("main");
    setTimeout(() => {
      sure = false;
      button.textContent = "Delete";
      button.classList.remove("main");
    }, 4000);
  });
  return button;
}

function playlist(p) {
  const item = new Playlist(p);
  const ref = remember(item);
  const facts = [count(p.tracks, "track"), p.tracks ? `about ${duration(p.duration)}` : null];
  const onAir = new OnAirSwitch();
  onAir.show({ id: p.id, name: p.name, on: p.on_air });
  const card = el("li", { "data-ref": ref, "data-playlist": p.id }, item.picture(),
    el("div", { class: "head" }, el("button", { type: "button", class: "name" }, p.name),
      el("span", { class: "dim" }, facts.filter(Boolean).join(" · "))),
    el("div", { class: "foot" },
      duplicating(p),
      deleting(p.name, async () => {
        await send("DELETE", `/api/playlists/${p.id}`);
        desk.forget(p.id);
      }),
      onAir.element));
  card.addEventListener("click", (e) => {
    if (!e.target.closest("button:not(.name), .switch")) attempt(() => desk.open(p.id));
  });
  return card;
}

/** Mark the playlist that is open, and tell which ones can be dragged into it. */
function mark() {
  const { draft } = desk;
  for (const card of document.querySelectorAll(".manage li")) {
    const selected = Number(card.dataset.playlist) === draft?.id;
    card.classList.toggle("selected", selected);
    card.querySelector(".name").setAttribute("aria-pressed", String(selected));
    const fits = draft && !find(card.dataset.ref).contains(draft.id);
    card.title = fits ? `Click to open it, or drag it into ${draft.name} to make it a part of that` : "Click to open it";
  }
}
desk.addEventListener("changed", mark);
