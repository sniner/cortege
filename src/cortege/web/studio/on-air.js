// The channels as those see them who run them: what plays, what comes next, what came
// before and how many listen.

import { active, button } from "../bar.js";
import * as player from "../player.js";
import { audience } from "./audience.js";
import { $, count, cover, duration, el, get, icon } from "./common.js";
import { desk } from "./editor/desk.js";
import { Track, remember, tools } from "./items.js";

const POLL = 5_000;
let drawn = "";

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
        : [el("p", {}, "There is no channel yet. Make a playlist and put it on air under Playlists.")]));
    }
  } catch (e) {
    drawn = "";
    page.replaceChildren(el("p", {}, `The channels could not be loaded (${e.message}).`));
  }
  if (!page.hidden) show.timer = setTimeout(() => page.hidden || show(), POLL);
}

player.events.addEventListener("change", () => $("#on-air").hidden || show());

function channel(c, chart) {
  const i = c.plays.findLastIndex((p) => p.start <= c.time);
  const edit = el("button", { type: "button" }, "Edit playlist");
  edit.addEventListener("click", () => desk.open(c.playlist));
  const lists = [
    ["Now", c.plays.slice(Math.max(i, 0), i + 1)],
    ["Next", c.plays.slice(i + 1)],
    ["Before", c.plays.slice(0, Math.max(i, 0)).reverse()],
  ];
  return el("section", { class: "running" },
    el("h2", {}, button(c), icon(c), c.name, el("span", { class: "dim" }, count(c.listeners, "listener")), edit),
    chart,
    ...lists.filter(([, plays]) => plays.length).map(([name, plays]) =>
      el("div", {}, el("h3", {}, name), el("ol", { class: "tracks" }, ...plays.map((p) => line(p, c.time))))));
}

function line(play, time) {
  const track = new Track(play);
  const ref = remember(track);
  // The clocks of the two computers may differ.
  const start = new Date(Date.now() + (play.start - time) * 1000);
  return el("li", { class: play.failed ? "missing" : null, "data-ref": ref }, el("a", { href: `#/album/${play.album.id}` },
    el("span", { class: "time" }, start.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })),
    cover(play.album, 96),
    el("span", { class: "text" }, play.title,
      el("span", { class: "sub" }, `${play.artist.join(", ")} · ${play.album.title}`
        + (play.failed ? " · could not be played" : ""))),
    el("span", { class: "time" }, duration(play.duration))), tools(track));
}
