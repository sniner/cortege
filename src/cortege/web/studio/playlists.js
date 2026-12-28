// All playlists: make them, open them, put them on air and delete them.

import { $, count, duration, el, get, send, toast } from "./common.js";
import { desk } from "./editor/desk.js";
import { Playlist, addButton, remember } from "./items.js";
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
    el("h2", {}, "Playlists"),
    el("ul", { class: "manage" }, ...lists.map(playlist)),
    adding("New playlist", async (name) => {
      const { id } = await send("POST", "/api/playlists", { name });
      await desk.open(id);
      location.hash = "#/library";
    }));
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
  if (!$("#playlists").hidden) show();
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
  const edit = el("button", { type: "button", class: "name" }, p.name);
  const facts = [count(p.tracks, "track"), p.tracks ? `about ${duration(p.duration)}` : null];
  const onAir = new OnAirSwitch();
  onAir.show({ id: p.id, name: p.name, on: p.on_air });
  const row = el("li", { "data-ref": ref }, item.picture(), edit, el("span", { class: "dim" }, facts.filter(Boolean).join(" · ")),
    onAir.element,
    addButton(item),
    deleting(p.name, async () => {
      await send("DELETE", `/api/playlists/${p.id}`);
      desk.forget(p.id);
    }));
  row.addEventListener("click", (e) => {
    if (!e.target.closest("button:not(.name), .switch")) attempt(() => desk.open(p.id));
  });
  return row;
}
