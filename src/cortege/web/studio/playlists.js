// All playlists and channels: make, rename, assign and delete them.

import { $, count, duration, el, get, icon, send, toast } from "./common.js";
import { desk } from "./editor/desk.js";
import { Playlist, addButton, remember } from "./items.js";

export async function show() {
  document.title = "Playlists · cortege";
  const page = $("#playlists");
  let lists;
  let channels;
  try {
    [lists, channels] = await Promise.all([get("/api/playlists"), get("/api/channels")]);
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
    }),
    el("h2", {}, "Channels"),
    channels.length ? el("ul", { class: "manage" }, ...channels.map((c) => channel(c, lists))) : null,
    lists.length
      ? adding("New channel", (name) => send("POST", "/api/channels", { name, playlist: lists[0].id }), lists)
      : el("p", { class: "dim" }, "A channel needs a playlist."));
}

desk.addEventListener("saved", () => $("#playlists").hidden || show());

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
  edit.addEventListener("click", () => attempt(() => desk.open(p.id)));
  const facts = [count(p.tracks, "track"), p.tracks ? `about ${duration(p.duration)}` : null,
    p.channels.length ? `on air: ${p.channels.join(", ")}` : null];
  return el("li", { "data-ref": ref }, item.picture(), edit, el("span", { class: "dim" }, facts.filter(Boolean).join(" · ")),
    addButton(item),
    deleting(p.name, async () => {
      await send("DELETE", `/api/playlists/${p.id}`);
      desk.forget(p.id);
    }));
}

/** The icon, a click on it chooses another one. */
function picture(c) {
  const button = el("button", { type: "button", class: "picture", title: "Choose an icon", "aria-label": `Choose an icon for ${c.name}` }, icon(c));
  button.addEventListener("click", () => {
    const file = el("input", { type: "file", accept: "image/*" });
    file.addEventListener("change", () => attempt(async () => {
      const response = await fetch(`/api/channels/${c.id}/icon`, { method: "PUT", body: file.files[0] });
      if (!response.ok) throw new Error((await response.json()).detail);
    }));
    file.click();
  });
  return button;
}

function channel(c, lists) {
  const name = el("input", { value: c.name, "aria-label": "Name of the channel", maxlength: 80 });
  const choice = el("select", { "aria-label": `Playlist of ${c.name}` }, ...lists.map((p) => new Option(p.name, p.id)));
  choice.value = c.playlist;
  const change = () => attempt(() =>
    send("PUT", `/api/channels/${c.id}`, { name: name.value, playlist: Number(choice.value) }));
  name.addEventListener("change", change);
  choice.addEventListener("change", change);
  const link = (path, text) => el("a", { href: path }, text);
  return el("li", {}, picture(c), name, el("span", { class: "dim" }, "plays"), choice,
    el("span", { class: "dim streams" }, "Streams: ", link(c.hls, "HLS"), " ", link(c.mp3, "MP3")),
    deleting(c.name, () => send("DELETE", `/api/channels/${c.id}`)));
}
