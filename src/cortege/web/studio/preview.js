// Listening outside of the channel: to a track, or to the transition between two. The
// channel goes on without sound in the meantime.

import * as player from "../player.js";
import { $, duration, toast } from "./common.js";

const UNKNOWN_GAIN = -6; // dB

const audio = $("#preview");
let playing = null; // { key, address, gain, parts }

const at = () => playing.parts.findIndex(({ to = Infinity }) => audio.currentTime < to);

/** The track that is heard, or null. */
export const previewed = () => (playing ? playing.parts[at()].track : null);
export const isPlaying = (key) => playing?.key === key;

/** Play a sound, or stop if it is playing. The key names it. A sound has an address, the
 * gain in dB that is still to be applied, and parts: the track that is heard, and to, the
 * second at which the next part begins. The last part has no to. */
export function listen(key, sound) {
  if (isPlaying(key)) return stop();
  const here = (playing = { key, ...sound });
  player.silence(true);
  level();
  audio.src = sound.address;
  audio.play().catch((e) => {
    if (e.name === "AbortError" || playing !== here) return;
    stop();
    toast(`${sound.parts.map(({ track }) => track.title).join(" or ")} cannot be played here.`);
  });
  changed();
}

function stop() {
  playing = null;
  audio.removeAttribute("src");
  audio.load();
  player.silence(false);
  changed();
}

function changed() {
  player.events.dispatchEvent(new Event("change"));
  draw();
}

function level() {
  // A channel is played with this change in volume, so tracks can be compared with it.
  const gain = Math.min(playing?.gain ?? UNKNOWN_GAIN, 0);
  audio.volume = player.loudness() * 10 ** (gain / 20);
}

function draw() {
  $("#player").classList.toggle("preview", Boolean(playing));
  const whole = playing?.parts.length === 1;
  $("#seek").hidden = !whole;
  if (!playing) return;
  const now = at();
  const { track, to } = playing.parts[now];
  const length = Number.isFinite(audio.duration) ? audio.duration : track.duration ?? 0;
  if (whole && !$("#seek").matches(":active")) Object.assign($("#seek"), { max: length, value: audio.currentTime });
  $("#playing-state").textContent = whole
    ? `Listening on its own · ${duration(audio.currentTime)} of ${duration(length)}`
    : transition(playing.parts[now + 1]?.track, Math.ceil((to ?? length) - audio.currentTime));
  $("#toggle").textContent = "■";
  $("#toggle").setAttribute("aria-label", "Stop");
}

const transition = (following, seconds) =>
  `Transition · ${following ? `${following.title} in ${seconds} s` : `${seconds} s left`}`;

let heard = null;
audio.addEventListener("timeupdate", () => {
  if (previewed() === heard) return draw();
  heard = previewed();
  changed();
});
audio.addEventListener("ended", stop);
player.events.addEventListener("volume", level);
$("#seek").addEventListener("input", (e) => (audio.currentTime = e.target.value));
$("#toggle").addEventListener("click", (e) => {
  if (!playing) return;
  e.stopImmediatePropagation(); // or the channel would be stopped as well
  stop();
});
