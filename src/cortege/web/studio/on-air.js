// The channels as those see them who run them: what plays, what comes next, what came
// before and how many listen.

import { active, button } from "../bar.js";
import * as player from "../player.js";
import { audience } from "./audience.js";
import { $, count, cover, duration, el, get, icon, toast } from "./common.js";
import { desk } from "./editor/desk.js";
import { Track, remember, tools } from "./items.js";

const POLL = 5_000;
let drawn = "";
const unfolded = new Set(); // ids of the channels whose program is shown

export async function show() {
  clearTimeout(show.timer);
  document.title = "On air · cortege";
  const page = $("#on-air");
  try {
    const channels = await get("/api/channels");
    const programs = await Promise.all(channels.map((c) => get(`/api/channels/${c.id}/program`)));
    const charts = new Map();
    const state = JSON.stringify(programs.map(({ time, ...rest }) => [rest, active(rest.id)]));
    if (state !== drawn || !page.childElementCount) {
      drawn = state;
      await Promise.all(channels.map(async (c) => charts.set(c.id, await audience(c.id))));
      page.replaceChildren(...(programs.length ? programs.map((c) => channel(c, charts.get(c.id)))
        : [el("p", {}, "There is no channel yet. Make a playlist and switch it on under Playlists.")]));
    }
  } catch (e) {
    drawn = "";
    page.replaceChildren(el("p", {}, `The channels could not be loaded (${e.message}).`));
  }
  if (page.hidden) return;
  // When a track ends, the next one is shown at once.
  const ends = [...page.querySelectorAll("[data-end]")].map((e) => e.dataset.end - Date.now() + 300).filter((ms) => ms > 0);
  show.timer = setTimeout(() => page.hidden || show(), Math.min(POLL, ...ends));
}

player.events.addEventListener("change", () => $("#on-air").hidden || show());

function channel(c, chart) {
  const i = c.plays.findLastIndex((p) => p.start <= c.time);
  const edit = el("button", { type: "button" }, "Edit playlist");
  edit.addEventListener("click", () => desk.open(c.playlist));
  const list = (plays) => el("ol", { class: "tracks" }, ...plays.map((p) => planned(p, c.time)));
  const link = (path, text) => el("a", { href: path }, text);
  const lists = [
    ["Next", c.plays.slice(i + 1)],
    ["Before", c.plays.slice(0, Math.max(i, 0)).reverse()],
  ];
  const program = el("details", {}, el("summary", {}, "Next and before"),
    ...lists.filter(([, plays]) => plays.length).map(([name, plays]) => el("div", {}, el("h3", {}, name), list(plays))),
    el("p", { class: "dim streams" }, "For other players: ", link(c.hls, "HLS"), " ", link(c.mp3, "MP3")));
  program.open = unfolded.has(c.id);
  program.addEventListener("toggle", () => (program.open ? unfolded.add(c.id) : unfolded.delete(c.id)));
  return el("section", { class: "running" },
    el("h2", {}, button(c), picture(c), c.name, el("span", { class: "dim" }, count(c.listeners, "listener")), edit),
    el("ol", { class: "tracks now" }, ...c.plays.slice(Math.max(i, 0), i + 1).map((p) => current(p, c.time))),
    chart,
    program);
}

/** The icon, a click on it chooses another one. */
function picture(c) {
  const button = el("button", { type: "button", class: "picture", title: "Choose an icon", "aria-label": `Choose an icon for ${c.name}` }, icon(c));
  button.addEventListener("click", () => {
    const file = el("input", { type: "file", accept: "image/*" });
    file.addEventListener("change", async () => {
      const response = await fetch(`/api/channels/${c.id}/icon`, { method: "PUT", body: file.files[0] });
      if (!response.ok) toast(`Not changed: ${(await response.json()).detail}.`);
      show();
    });
    file.click();
  });
  return button;
}

// The clocks of the two computers may differ.
const here = (at, time) => Date.now() + (at - time) * 1000;

/** The track that plays now, with the time that is left. */
function current(play, time) {
  const left = el("span", { class: "time", "data-end": here(play.start + play.duration, time) });
  countDown(left);
  return line(play, null, left);
}

function countDown(left) {
  left.textContent = `${duration(Math.max(left.dataset.end - Date.now(), 0) / 1000)} left`;
}

setInterval(() => $("#on-air").hidden || document.querySelectorAll("#on-air [data-end]").forEach(countDown), 1000);

/** A track of the program, with the time it starts and its length. */
function planned(play, time) {
  const start = new Date(here(play.start, time)).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return line(play, el("span", { class: "time", title: "Start" }, start),
    el("span", { class: "time", title: "Length" }, duration(play.duration)));
}

function line(play, before, after) {
  const track = new Track(play);
  const ref = remember(track);
  return el("li", { class: play.failed ? "missing" : null, "data-ref": ref }, el("a", { href: `#/album/${play.album.id}` },
    ...(before ? [before] : []),
    cover(play.album, 96),
    el("span", { class: "text" }, play.title,
      el("span", { class: "sub" }, `${play.artist.join(", ")} · ${play.album.title}`
        + (play.failed ? " · could not be played" : ""))),
    after), tools(track));
}
