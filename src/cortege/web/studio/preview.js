// Listening to a single track. The channel goes on without sound in the meantime.

import * as player from "../player.js";
import { $, duration, toast } from "./common.js";
import { find } from "./items.js";

const audio = $("#preview");
let track = null;

export const previewed = () => track;

function level() {
  // A channel is played with this change in volume, so tracks can be compared with it.
  const gain = Math.min(track?.track_gain ?? -6, 0);
  audio.volume = player.loudness() * 10 ** (gain / 20);
}

function draw() {
  $("#player").classList.toggle("preview", Boolean(track));
  $("#seek").hidden = !track;
  if (!track) return;
  const length = Number.isFinite(audio.duration) ? audio.duration : track.duration ?? 0;
  if (!$("#seek").matches(":active")) Object.assign($("#seek"), { max: length, value: audio.currentTime });
  $("#playing-state").textContent = `Listening on its own · ${duration(audio.currentTime)} of ${duration(length)}`;
  $("#toggle").textContent = "■";
  $("#toggle").setAttribute("aria-label", "Stop");
}

function preview(chosen) {
  if (track === chosen) return stop();
  track = chosen;
  player.silence(true);
  level();
  const [album, id] = [track.album.id, track.id].map(encodeURIComponent);
  audio.src = `/api/albums/${album}/tracks/${id}/audio`;
  audio.play().catch((e) => {
    if (e.name === "AbortError" || track !== chosen) return;
    stop();
    toast(`${chosen.title} cannot be played in this browser.`);
  });
  changed();
}

function stop() {
  track = null;
  audio.removeAttribute("src");
  audio.load();
  player.silence(false);
  changed();
}

function changed() {
  player.events.dispatchEvent(new Event("change"));
  draw();
}

audio.addEventListener("timeupdate", draw);
audio.addEventListener("ended", stop);
player.events.addEventListener("volume", level);
$("#seek").addEventListener("input", (e) => (audio.currentTime = e.target.value));
$("#toggle").addEventListener("click", (e) => {
  if (!track) return;
  e.stopImmediatePropagation(); // or the channel would be stopped as well
  stop();
});
document.addEventListener("click", (e) => {
  const ref = e.target.closest("[data-preview]")?.dataset.preview;
  if (ref) preview(find(ref).data);
});
