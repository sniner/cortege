// The bar at the bottom of the studio that plays a channel.

import { current, elapsed, start as watch } from "../channels.js";
import { $, cover, duration, el } from "../common.js";
import * as player from "../player.js";

let options = {};

function draw() {
  const other = options.instead();
  const { channel, on } = player.state;
  $("#player").hidden = !channel && !other;
  $("#stop-channel").hidden = Boolean(other); // the other button stops a track on its own
  if (other) return title(other, `other ${other.album.id} ${other.id}`);
  if (!channel) return;
  const track = current(channel);
  const time = track && on ? `${duration(elapsed(channel, track))} of ${duration(track.duration)}` : "Paused";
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
  const link = options.link(track);
  $("#playing-cover").replaceChildren(link ? el("a", { href: link }, picture) : picture);
  return true;
}

/** Options: link(track) gives the address for the cover, instead() a track that is shown
 * in place of the channel. */
export async function start(settings) {
  options = settings;
  $("#toggle").addEventListener("click", () => {
    if (!options.instead()) player.toggle(player.state.channel);
  });
  $("#stop-channel").addEventListener("click", () => player.stop());
  await watch(draw);
}
