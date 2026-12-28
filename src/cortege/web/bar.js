// The bar at the bottom that plays a channel, and what is known about the channels.

import { $, cover, duration, el, get } from "./common.js";
import * as player from "./player.js";

const POLL = 10_000;
let offset = 0; // clock of the server minus the clock of this computer, in seconds
let heard = null; // the channel being played, with its last plays
let options = {};

export let channels = [];
export let problem = ""; // why the channels are not known

export const active = (id) => player.state.on && player.state.channel.id === id;

/** The moment to show: that of the sound for the channel being heard. */
const moment = (id) => (active(id) && player.heard()) || Date.now() / 1000 + offset;

/** The track of a channel at this moment, as far as it is known. */
export function current(channel) {
  const latest = channels.find((c) => c.id === channel.id)?.now;
  if (!active(channel.id) || heard?.id !== channel.id) return latest;
  const time = moment(channel.id);
  return heard.plays.findLast((p) => p.start <= time) ?? latest;
}

async function poll() {
  clearTimeout(poll.timer);
  try {
    channels = await get("/api/channels");
    // What is heard is behind the clock, so the plays before the current one matter.
    const id = player.state.channel?.id;
    if (channels.some((c) => c.id === id)) {
      heard = await get(`/api/channels/${id}`);
      offset = heard.time - Date.now() / 1000;
    }
    problem = "";
  } catch {
    problem = "The service does not answer.";
  }
  poll.timer = setTimeout(poll, POLL);
  draw();
}

export function button(channel) {
  const on = active(channel.id);
  const node = el("button", { type: "button", class: "play", "aria-label": `${on ? "Pause" : "Play"} ${channel.name}` },
    on ? "❚❚" : "▶\ufe0e");
  node.addEventListener("click", () => player.toggle(channel));
  return node;
}

function draw() {
  options.drawn?.();
  const other = options.instead?.();
  const { channel, on } = player.state;
  $("#player").hidden = !channel && !other;
  if (other) return title(other, `other ${other.album.id} ${other.id}`);
  if (!channel) return;
  const track = current(channel);
  const place = track ? moment(channel.id) - track.start : 0;
  const time = track && on ? `${duration(Math.min(place, track.duration))} of ${duration(track.duration)}` : "Paused";
  $("#playing-state").textContent = player.state.problem || `${channel.name} · ${time}`;
  $("#toggle").textContent = on ? "❚❚" : "▶\ufe0e";
  $("#toggle").setAttribute("aria-label", on ? "Pause" : "Play");
  if (track && title(track, `${channel.id} ${track.album.id} ${track.id}`)) player.announce(track);
}

let shown = null;

/** Show a track in the bar; return whether it is another one than before. */
function title(track, now) {
  if (shown === now) return false;
  shown = now;
  $("#playing-title").textContent = track.title;
  $("#playing-artist").textContent = [track.artist.join(", "), track.album.title].filter(Boolean).join(" · ");
  const picture = cover(track.album, 96);
  const link = options.link?.(track);
  $("#playing-cover").replaceChildren(link ? el("a", { href: link }, picture) : picture);
  return true;
}

/** Options: drawn() is called every second and after each change, link(track) gives the
 * address for the cover, instead() a track that is shown in place of the channel. */
export async function start(settings) {
  options = settings;
  $("#toggle").addEventListener("click", () => {
    if (!options.instead?.()) player.toggle(player.state.channel);
  });
  player.events.addEventListener("change", () => {
    draw();
    // The number of listeners changes a moment later.
    clearTimeout(poll.timer);
    poll.timer = setTimeout(poll, 500);
  });
  setInterval(draw, 1000);
  await poll();
}
