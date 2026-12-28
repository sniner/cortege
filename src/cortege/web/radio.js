// The channels: what they play now, what comes next and what came before.

import { $, count, cover, duration, el, get } from "./common.js";
import * as player from "./player.js";

const POLL = 10_000;
let channels = [];
let program = null; // the channel whose plays are shown, with its plays
let chosen = null; // id
let offset = 0; // clock of the server minus the clock of this computer, in seconds
let drawn = ""; // what the page shows, to draw only what has changed

const selected = () => chosen ?? player.state.channel?.id ?? channels[0]?.id;
const active = (id) => player.state.on && player.state.channel.id === id;

/** The moment to show: that of the sound for the channel being heard. */
function moment(id) {
  return (active(id) && player.heard()) || Date.now() / 1000 + offset;
}

const at = (plays, time) => plays.findLastIndex((p) => p.start <= time);

/** The track of a channel at this moment, as far as it is known. */
function current(channel) {
  const plays = known.get(channel.id)?.plays ?? [];
  return plays[at(plays, moment(channel.id))] ?? channel.now;
}

const known = new Map(); // id -> channel with its plays

async function poll() {
  try {
    channels = await get("/api/channels");
    const wanted = new Set([selected(), player.state.channel?.id].filter(Boolean));
    for (const id of wanted) {
      if (!channels.some((c) => c.id === id)) continue;
      const channel = await get(`/api/channels/${id}`);
      known.set(id, channel);
      offset = channel.time - Date.now() / 1000;
    }
    program = known.get(selected()) ?? null;
    $("#silent").hidden = channels.length > 0;
    $("#silent").textContent = "There is no channel yet. Make one from a list of files with: "
      + "cortege --library DIR import FILE --channel NAME";
  } catch (e) {
    $("#silent").hidden = false;
    $("#silent").textContent = "The service does not answer.";
  }
  clearTimeout(poll.timer);
  poll.timer = setTimeout(poll, POLL);
  draw();
}

/** A colour of its own for every name. */
function icon(channel) {
  let hue = 0;
  for (const c of channel.name) hue = (hue * 31 + c.codePointAt(0)) % 360;
  const box = el("span", { class: "icon", "aria-hidden": "true" }, channel.name.trim().charAt(0).toUpperCase());
  box.style.background = `hsl(${hue} 45% 38%)`;
  return box;
}

function button(channel) {
  const on = active(channel.id);
  const node = el("button", { type: "button", class: "play", "aria-label": `${on ? "Pause" : "Play"} ${channel.name}` },
    on ? "❚❚" : "▶\ufe0e");
  node.addEventListener("click", (e) => {
    e.stopPropagation();
    chosen = channel.id;
    player.toggle(channel);
  });
  return node;
}

function card(channel) {
  const track = current(channel);
  const node = el("div", { class: "channel" + (channel.id === selected() ? " on" : "") },
    track ? cover(track.album, 320) : icon(channel),
    el("div", { class: "text" },
      el("span", { class: "name" }, icon(channel), channel.name),
      el("span", { class: "title" }, track?.title ?? "Nothing to play"),
      el("span", { class: "sub" }, track?.artist.join(", ") ?? ""),
      el("span", { class: "sub" }, count(channel.listeners, "listener"))),
    button(channel));
  node.addEventListener("click", () => {
    chosen = channel.id;
    poll();
  });
  return node;
}

const clock = (time) => new Date((time - offset) * 1000)
  .toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

function line(play) {
  return el("li", { class: play.failed ? "missing" : null }, el("a", { href: `#/album/${play.album.id}` },
    el("span", { class: "time" }, clock(play.start)),
    cover(play.album, 96),
    el("span", { class: "text" }, play.title,
      el("span", { class: "sub" }, `${play.artist.join(", ")} · ${play.album.title}`
        + (play.failed ? " · could not be played" : ""))),
    el("span", { class: "time" }, duration(play.duration))));
}

function draw() {
  const track = player.state.channel && current(player.state.channel);
  bar(track);
  if ($("#radio").hidden) return;
  const i = program ? at(program.plays, moment(program.id)) : -1;
  const state = JSON.stringify([channels, program?.id, program?.plays, i, selected(),
    player.state.on, player.state.channel?.id, channels.map((c) => current(c)?.start)]);
  if (state === drawn) return;
  drawn = state;
  $("#channels").replaceChildren(...channels.map(card));
  const lists = program ? [
    ["Next", program.plays.slice(i + 1)],
    ["Before", program.plays.slice(0, Math.max(i, 0)).reverse()],
  ] : [];
  $("#program").replaceChildren(...lists.filter(([, plays]) => plays.length)
    .map(([name, plays]) => el("section", {}, el("h2", {}, name), el("ol", { class: "tracks" }, ...plays.map(line)))));
}

let announced = null;

function bar(track) {
  const { channel, on, problem } = player.state;
  $("#player").hidden = !channel;
  if (!channel) return;
  const place = track ? moment(channel.id) - track.start : 0;
  const time = track && on ? `${duration(Math.min(place, track.duration))} of ${duration(track.duration)}` : "Paused";
  $("#playing-state").textContent = problem || `${channel.name} · ${time}`;
  $("#toggle").textContent = on ? "❚❚" : "▶\ufe0e";
  $("#toggle").setAttribute("aria-label", on ? "Pause" : "Play");
  const now = track && `${channel.id} ${track.album.id} ${track.id}`;
  if (!track || announced === now) return;
  announced = now;
  $("#playing-title").textContent = track.title;
  $("#playing-artist").textContent = `${track.artist.join(", ")} · ${track.album.title}`;
  $("#playing-cover").replaceChildren(el("a", { href: `#/album/${track.album.id}` }, cover(track.album, 96)));
  document.title = `${track.title} · cortege`;
  player.announce(track);
}

export function show() {
  document.title = "cortege";
  scrollTo(0, 0);
  drawn = "";
  draw();
}

export async function start() {
  $("#toggle").addEventListener("click", () => player.toggle(player.state.channel));
  player.events.addEventListener("change", () => {
    draw();
    // The number of listeners changes a moment later.
    clearTimeout(poll.timer);
    poll.timer = setTimeout(poll, 500);
  });
  setInterval(draw, 1000);
  await poll();
}
