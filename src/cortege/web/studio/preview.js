// Listening outside of the channel: to a track, or to parts of some tracks one after the
// other. The channel goes on without sound in the meantime.

import * as player from "../player.js";
import { $, duration, toast } from "./common.js";

const UNKNOWN_GAIN = -6; // dB

const audio = $("#preview");
let playing = null; // { key, parts, at }

const part = () => playing?.parts[playing.at];

/** The track that is heard, or null. */
export const previewed = () => part()?.track ?? null;
export const isPlaying = (key) => playing?.key === key;

/** Play parts of tracks, or stop if they are playing. The key names them. A part has the
 * track, its gain in dB, and from and to in seconds, both optional. A negative from counts
 * from the end of the track. */
export function listen(key, parts) {
  if (isPlaying(key)) return stop();
  playing = { key, parts, at: 0 };
  player.silence(true);
  begin();
}

function begin() {
  const { track } = part();
  const here = playing;
  level();
  const [album, id] = [track.album.id, track.id].map(encodeURIComponent);
  audio.src = `/api/albums/${album}/tracks/${id}/audio`;
  audio.play().catch((e) => {
    if (e.name === "AbortError" || playing !== here) return;
    stop();
    toast(`${track.title} cannot be played in this browser.`);
  });
  changed();
}

function next() {
  if (!playing) return;
  if (playing.at + 1 === playing.parts.length) return stop();
  playing.at += 1;
  begin();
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
  const gain = Math.min(part()?.gain ?? UNKNOWN_GAIN, 0);
  audio.volume = player.loudness() * 10 ** (gain / 20);
}

function draw() {
  $("#player").classList.toggle("preview", Boolean(playing));
  const whole = playing?.parts.length === 1;
  $("#seek").hidden = !whole;
  if (!playing) return;
  const { track, to } = part();
  const length = Number.isFinite(audio.duration) ? audio.duration : track.duration ?? 0;
  if (whole && !$("#seek").matches(":active")) Object.assign($("#seek"), { max: length, value: audio.currentTime });
  $("#playing-state").textContent = whole
    ? `Listening on its own · ${duration(audio.currentTime)} of ${duration(length)}`
    : transition(playing.parts[playing.at + 1]?.track, Math.ceil((to ?? length) - audio.currentTime));
  $("#toggle").textContent = "■";
  $("#toggle").setAttribute("aria-label", "Stop");
}

const transition = (following, seconds) =>
  `Transition · ${following ? `${following.title} in ${seconds} s` : `${seconds} s left`}`;

audio.addEventListener("loadedmetadata", () => {
  const { from = 0 } = part() ?? {};
  if (from) audio.currentTime = from < 0 ? Math.max(audio.duration + from, 0) : from;
});
audio.addEventListener("timeupdate", () => {
  if (audio.currentTime >= (part()?.to ?? Infinity)) next();
  else draw();
});
audio.addEventListener("ended", next);
player.events.addEventListener("volume", level);
$("#seek").addEventListener("input", (e) => (audio.currentTime = e.target.value));
$("#toggle").addEventListener("click", (e) => {
  if (!playing) return;
  e.stopImmediatePropagation(); // or the channel would be stopped as well
  stop();
});
