// What is known about the channels: their tracks, and which one is being heard.

import { el, get } from "./common.js";
import * as player from "./player.js";

const POLL = 10_000;
let offset = 0; // clock of the server minus the clock of this computer, in seconds
let heard = null; // the channel that was chosen, with its last plays
let delay = 0; // how far the sound is behind the clock, in seconds
let polls = 0;
let drawn = () => {};

export let channels = [];
export let problem = ""; // why the channels are not known

export const active = (id) => player.state.on && player.state.channel.id === id;

/** The moment to show for the channel that was chosen: that of its sound. After a pause it
 * begins as far behind the clock as before, so the delay counts during the pause too. */
function moment(id) {
  const now = Date.now() / 1000 + offset;
  const sound = active(id) && player.heard();
  if (sound) delay = now - sound;
  return now - delay;
}

/** The track of a channel at this moment, as far as it is known. */
export function current(channel) {
  const latest = channels.find((c) => c.id === channel.id)?.now;
  if (player.state.channel?.id !== channel.id || heard?.id !== channel.id) return latest;
  const time = moment(channel.id);
  return heard.plays.findLast((p) => p.start <= time) ?? latest;
}

/** How many seconds of its current track have been played. */
export function elapsed(channel, track) {
  return Math.max(0, Math.min(moment(channel.id) - track.start, track.duration));
}

/** The tracks before the current one, the latest first. Only those of the channel that
 * was chosen are known. Files that were played once are not among them. */
export function played(channel) {
  const now = current(channel);
  if (heard?.id !== channel.id || !now) return [];
  return heard.plays.filter((p) => p.start < now.start && !p.clip && !p.failed).reverse();
}

/** The clock of this computer at a time of the server. */
export const here = (time) => new Date((time - offset) * 1000);

async function poll() {
  const mine = ++polls;
  clearTimeout(poll.timer);
  let [found, latest, trouble] = [channels, heard, ""];
  try {
    found = await get("/api/channels");
    // What is heard is behind the clock, so the plays before the current one matter.
    const id = player.state.channel?.id;
    if (found.some((c) => c.id === id)) latest = await get(`/api/channels/${id}`);
  } catch {
    trouble = "The service does not answer.";
  }
  if (mine !== polls) return; // a later one has begun
  if (latest !== heard) offset = latest.time - Date.now() / 1000;
  [channels, heard, problem] = [found, latest, trouble];
  poll.timer = setTimeout(poll, POLL);
  drawn();
}

export function button(channel) {
  const on = active(channel.id);
  const node = el("button", { type: "button", class: "play", "aria-label": `${on ? "Pause" : "Play"} ${channel.name}` },
    on ? "❚❚" : "▶\ufe0e");
  node.addEventListener("click", () => player.toggle(channel));
  return node;
}

/** draw() is called every second and after each change. */
export async function start(draw) {
  drawn = draw;
  player.events.addEventListener("change", () => {
    draw();
    if (heard?.id !== player.state.channel?.id) return void poll();
    // The number of listeners changes a moment later.
    clearTimeout(poll.timer);
    poll.timer = setTimeout(poll, 500);
  });
  setInterval(draw, 1000);
  await poll();
}
