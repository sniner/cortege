// The dashboard of those who run the channels: the state of the service, and for every
// channel what plays, how many listen, what comes next and what came before.

import { active } from "../channels.js";
import * as player from "../player.js";
import { audience } from "./audience.js";
import { $, count, cover, duration, el, get, icon, request, send, toast, user } from "./common.js";
import { desk } from "./editor/desk.js";
import { Track, remember } from "./items.js";
import { listenButton } from "./listen-button.js";
import { facts, unreachable } from "./status.js";

const POLL = 5_000;
let drawn = "";
const unfolded = new Set(); // which parts of which channels are shown
const adding = new Set(); // ids of the channels a file is being sent to

export async function show() {
  clearTimeout(show.timer);
  document.title = "On air · cortege";
  const page = $("#on-air");
  const cards = $("#stations");
  try {
    const channels = await get("/api/channels");
    const programs = await Promise.all(channels.map((c) => get(`/api/channels/${c.id}/program`)));
    $("#status").replaceChildren(...await facts(channels));
    const state = JSON.stringify(programs.map(({ time, ...rest }) => [rest, active(rest.id), adding.has(rest.id)]));
    if (state !== drawn) {
      const charts = await Promise.all(channels.map(audience));
      cards.replaceChildren(...(programs.length ? programs.map((c, i) => card(c, charts[i]))
        : [el("p", {}, "There is no channel yet. Make a playlist and switch it on under Playlists.")]));
      drawn = state;
      mark();
    }
    page.classList.remove("lost");
  } catch {
    // What was known last stays in view.
    page.classList.add("lost");
    $("#status").replaceChildren(unreachable());
  }
  if (page.hidden) return;
  // When a track ends, the next one is shown at once.
  const ends = [...page.querySelectorAll("[data-end]")].map((e) => e.dataset.end - Date.now() + 300).filter((ms) => ms > 0);
  show.timer = setTimeout(() => page.hidden || show(), Math.min(POLL, ...ends));
}

const refresh = () => $("#on-air").hidden || show();
player.events.addEventListener("change", refresh);

/** Mark the channel whose playlist is shown beside the page. */
function mark() {
  for (const node of document.querySelectorAll(".station")) {
    const selected = Number(node.dataset.playlist) === desk.root;
    node.classList.toggle("selected", selected);
    node.querySelector(".name").setAttribute("aria-pressed", String(selected));
  }
}
desk.addEventListener("changed", mark);

async function select(c) {
  try {
    if (desk.draft?.id !== c.playlist) await desk.open(c.playlist);
  } catch (e) {
    toast(`The playlist could not be opened (${e.message}).`);
  }
}

function card(c, chart) {
  const i = Math.max(c.plays.findLastIndex((p) => p.start <= c.time), 0);
  const now = c.plays[i];
  const waiting = c.plays.slice(i + 1).filter((p) => p.clip);
  const [showTimeline, program] = timeline(c, i);
  const [showSharing, access] = sharing(c);
  const node = el("section", { class: "station", "data-playlist": c.playlist },
    el("div", { class: "head" }, picture(c), el("button", { type: "button", class: "name", title: "Show the playlist" }, c.name), c.open ? openMark() : null),
    now ? current(now, c.time) : el("p", { class: "dim" }, "Nothing to play. The playlist is empty, or its files are missing."),
    ...waiting.map((p) => next(c, p)),
    chart,
    el("div", { class: "foot" }, el("div", { class: "folds" }, showTimeline, showSharing), now ? insertButton(c) : null, channelButton(c)),
    program,
    access);
  node.addEventListener("click", (e) => {
    if (!e.target.closest("button:not(.name), a, .program")) select(c);
  });
  return node;
}

/** A part of the card that can be hidden, and the button that shows it. */
function folded(c, name, ...content) {
  const key = `${name} ${c.id}`;
  const part = el("div", { class: "program" }, ...content);
  const fold = el("button", { type: "button", class: "fold" }, name);
  const draw = () => {
    part.hidden = !unfolded.has(key);
    fold.setAttribute("aria-expanded", String(!part.hidden));
  };
  fold.addEventListener("click", () => {
    if (!unfolded.delete(key)) unfolded.add(key);
    draw();
  });
  draw();
  return [fold, part];
}

function timeline(c, i) {
  const list = (plays) => el("ol", { class: "tracks" }, ...plays.map((p) => planned(p, c.time)));
  const lists = [["Up next", c.plays.slice(i + 1)], ["Played", c.plays.slice(0, i).reverse()]];
  return folded(c, "Timeline",
    ...lists.filter(([, plays]) => plays.length).flatMap(([name, plays]) => [el("h3", {}, name), list(plays)]));
}

/** How others can listen. */
function sharing(c) {
  const link = (path, text) => el("a", { href: path }, text);
  return folded(c, "Sharing",
    el("p", { class: "dim streams" }, "For other players: ", link(c.hls, "HLS"), " ", link(c.mp3, "MP3"),
      ...(c.open ? [] : [" with a ", link("/account/#tokens", "token")])),
    user.role === "admin" ? openSwitch(c) : c.open ? el("p", { class: "dim" }, "Everyone can listen, without an account.") : null);
}

/** Whether people without an account can listen. */
function openSwitch(c) {
  const box = el("input", { type: "checkbox", role: "switch" });
  box.checked = c.open;
  box.addEventListener("change", async () => {
    box.disabled = true;
    try {
      await send("PUT", `/api/channels/${c.id}/open`, { on: box.checked });
      toast(box.checked ? `Everyone can listen to ${c.name} now.` : `Only people with an account can listen to ${c.name} now.`);
    } catch (e) {
      toast(`Not changed: ${e.message}.`);
    }
    show();
  });
  return el("label", { class: c.open ? "switch on" : "switch" }, box, "Everyone can listen, without an account");
}

/** A transmitter after the name: whoever runs an open channel may need a licence for the
 * music, so it has to be seen at once. */
function openMark() {
  const text = "Open: everyone can listen, without an account";
  const mark = el("span", { class: "open-mark", role: "img", title: text, "aria-label": text });
  mark.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="9" r="1.7"/>'
    + '<path d="M12 12.5V22M8.8 5.8a4.5 4.5 0 0 0 0 6.4M15.2 5.8a4.5 4.5 0 0 1 0 6.4M6.3 3.3a8 8 0 0 0 0 11.4M17.7 3.3a8 8 0 0 1 0 11.4"/></svg>';
  return mark;
}

function channelButton(c) {
  const on = active(c.id);
  const node = el("button", { type: "button", class: on ? "main" : null }, on ? "■ Stop" : "▶\ufe0e Listen");
  node.addEventListener("click", () => player.toggle(c));
  return node;
}

// Files that are played once

/** Let the user choose a file; then(file) gets it. */
function choose(accept, then) {
  const field = el("input", { type: "file", accept });
  field.addEventListener("change", () => then(field.files[0]));
  field.click();
}

function insertButton(c) {
  const busy = adding.has(c.id);
  const node = el("button", { type: "button", title: "Play an audio file from this computer once, after the current track" },
    busy ? "Adding…" : "Insert file…");
  node.disabled = busy;
  node.addEventListener("click", () => choose("audio/*", (file) => insert(c, file)));
  return node;
}

async function insert(c, file) {
  adding.add(c.id);
  show();
  try {
    const name = file.name.replace(/\.[^.]+$/, "").slice(0, 80) || "File";
    const response = await request(`/api/channels/${c.id}/clips?${new URLSearchParams({ name })}`,
      { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
    const answer = await response.json();
    if (!response.ok) throw new Error(typeof answer.detail === "string" ? answer.detail : `error ${response.status}`);
    toast(`${answer.title} will be played once on ${c.name}.`);
  } catch (e) {
    toast(`Not added: ${e.message}.`);
  }
  adding.delete(c.id);
  show();
}

/** A file that waits for its turn. */
function next(c, play) {
  const remove = el("button", { type: "button" }, "Remove");
  remove.addEventListener("click", async () => {
    try {
      await send("DELETE", `/api/channels/${c.id}/clips/${play.id}`);
    } catch (e) {
      toast(`Not removed: ${e.message}.`);
    }
    show();
  });
  return el("div", { class: "waiting" }, el("span", { class: "text" }, el("span", { class: "dim" }, "Next, once: "), play.title),
    el("span", { class: "time" }, duration(play.duration)), remove);
}

/** The icon, a click on it chooses another one. */
function picture(c) {
  const button = el("button", { type: "button", class: "picture", title: "Choose an icon", "aria-label": `Choose an icon for ${c.name}` }, icon(c));
  button.addEventListener("click", () => choose("image/*", async (file) => {
    const response = await request(`/api/channels/${c.id}/icon`, { method: "PUT", body: file });
    if (!response.ok) toast(`Not changed: ${(await response.json()).detail}.`);
    show();
  }));
  return button;
}

// Tracks

// The clocks of the two computers may differ.
const here = (at, time) => Date.now() + (at - time) * 1000;

const origin = (play) => (play.clip ? "Played once"
  : `${play.artist.join(", ")} · ${play.album.title}`) + (play.failed ? " · could not be played" : "");

/** The track that plays now, with the time that is left. */
function current(play, time) {
  const left = el("span", { class: "time", "data-end": here(play.start + play.duration, time) });
  countDown(left);
  const title = play.clip ? play.title : el("a", { href: `#/album/${play.album.id}`, title: "Show the album" }, play.title);
  return el("div", { class: "now" }, cover(play.album, 96),
    el("span", { class: "text" }, title, el("span", { class: "sub" }, origin(play))), left);
}

function countDown(left) {
  left.textContent = `${duration(Math.max(left.dataset.end - Date.now(), 0) / 1000)} left`;
}

setInterval(() => {
  if ($("#on-air").matches("[hidden], .lost")) return;
  document.querySelectorAll("#on-air [data-end]").forEach(countDown);
}, 1000);

/** A track of the program, with the time it starts and its length. */
function planned(play, time) {
  const start = new Date(here(play.start, time)).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const cells = [
    el("span", { class: "time", title: "Start" }, start),
    cover(play.album, 96),
    el("span", { class: "text" }, play.title, el("span", { class: "sub" }, origin(play))),
    el("span", { class: "time", title: "Length" }, duration(play.duration)),
  ];
  const missing = play.failed ? "missing" : null;
  // It is not in the library, so it can neither be opened nor put into a playlist.
  if (play.clip) return el("li", { class: missing }, el("div", { class: "track" }, ...cells));
  const track = new Track(play);
  const ref = remember(track);
  return el("li", { class: missing, "data-ref": ref }, el("a", { href: `#/album/${play.album.id}` }, ...cells),
    el("span", { class: "tools" }, listenButton(track)));
}
