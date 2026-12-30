// Plays a channel. The stream tells the time of the sound that is being heard, and with
// it the page finds out which track that is.

import { $, el } from "./common.js";

const REPORT = 15_000; // how often the player says that somebody listens
const audio = $("#audio");
const random = () => [...crypto.getRandomValues(new Uint8Array(16))]
  .map((b) => b.toString(16).padStart(2, "0")).join("");

let listener = ""; // another one each time, because the stream of one who has left is over
let hls = null;
let library = null; // the loading of hls.js
let reporting = null;
let silent = false;
let sounding = false; // until then, the position is that of the stream before

export const state = { channel: null, on: false, problem: "" };
export const events = new EventTarget();
const changed = () => events.dispatchEvent(new Event("change"));

/** Unix time of the sound being heard, or null if it is not known. */
export function heard() {
  if (!state.on || !sounding) return null;
  const start = audio.getStartDate?.().getTime();
  const time = hls ? hls.playingDate?.getTime() : start && start + audio.currentTime * 1000;
  return time ? time / 1000 : null;
}

function load() {
  library ??= new Promise((resolve, reject) => {
    const script = el("script", { src: new URL("vendor/hls.js", import.meta.url) });
    script.onload = () => resolve(window.Hls);
    script.onerror = () => {
      library = null;
      reject(new Error("the player could not be loaded"));
    };
    document.head.append(script);
  });
  return library;
}

export async function play(channel) {
  release();
  Object.assign(state, { channel, on: true, problem: "" });
  listener = random();
  sounding = false;
  changed();
  try {
    // Safari plays HLS itself, also in the background of a phone.
    if (audio.getStartDate) {
      audio.pause(); // or an iPhone plays a moment of the channel before again
      audio.src = `${channel.hls}?listener=${listener}`;
    } else await attach(channel);
    await audio.play();
    report();
    clearInterval(reporting);
    reporting = setInterval(report, REPORT);
  } catch (e) {
    // AbortError: another channel or pause was chosen in the meantime.
    if (e.name !== "AbortError" && state.channel === channel) fail(e.message);
  }
}

async function attach(channel) {
  const Hls = await load();
  if (state.channel !== channel || !state.on) throw new DOMException("", "AbortError");
  if (!Hls.isSupported()) {
    audio.src = channel.mp3;
    return;
  }
  hls = new Hls({ enableWorker: false });
  hls.on(Hls.Events.ERROR, (_, e) => {
    if (!e.fatal || !state.on) return;
    if (e.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError();
    else again();
  });
  hls.loadSource(channel.hls);
  hls.attachMedia(audio);
}

/** The connection is gone or the service restarts: try until it works. */
function again() {
  const { channel } = state;
  state.problem = "No connection, trying again";
  changed();
  setTimeout(() => state.on && state.channel === channel && play(channel), 3000);
}

function fail(problem) {
  pause();
  state.problem = problem;
  changed();
}

/** Live sound cannot be continued later, so play() begins anew at the present. The
 * source stays for the lock screen, but an iPhone suspends an installed page that is paused
 * and removes the player from there after 10 to 15 seconds. Safari goes on loading a stream
 * that is paused until the service, told by leave(), declares it over. */
export function pause() {
  audio.pause();
  hls?.stopLoad();
  clearInterval(reporting);
  if (state.on) leave();
  state.on = false;
  changed();
}

/** Forget the channel. A phone also removes the player from its lock screen then. */
export function stop() {
  release();
  clearInterval(reporting);
  Object.assign(state, { channel: null, on: false, problem: "" });
  audio.removeAttribute("src");
  audio.load();
  changed();
}

function release() {
  if (state.on && state.channel) leave();
  hls?.destroy();
  hls = null;
}

const address = () => `/api/channels/${state.channel.id}/listeners/${listener}`;
const report = () => fetch(address(), { method: "PUT" }).catch(() => {});
const leave = () => fetch(address(), { method: "DELETE", keepalive: true }).catch(() => {});

export function toggle(channel) {
  if (state.on && state.channel?.id === channel.id) pause();
  else play(channel);
}

/** For the lock screen and media keys. */
export function announce(track) {
  if (!("mediaSession" in navigator)) return;
  const picture = track.album.cover && new URL(`${track.album.cover}?size=800`, location.href).href;
  navigator.mediaSession.metadata = new MediaMetadata({
    title: track.title,
    artist: track.artist.join(", "),
    album: track.album.title,
    artwork: picture ? [{ src: picture, sizes: "800x800", type: "image/jpeg" }] : [],
  });
}

if ("mediaSession" in navigator) {
  navigator.mediaSession.setActionHandler("play", () => state.channel && play(state.channel));
  navigator.mediaSession.setActionHandler("pause", pause);
  navigator.mediaSession.setActionHandler("stop", pause);
}
audio.addEventListener("playing", () => {
  sounding = state.on;
  state.problem = "";
  changed();
});
// Paused from outside, for example because headphones were removed.
audio.addEventListener("pause", () => state.on && !silent && !audio.ended && audio.readyState > 2 && pause());
audio.addEventListener("error", () => state.on && !hls && audio.getAttribute("src") && again());
addEventListener("pagehide", () => state.on && leave());

const volume = $("#volume");
volume.value = localStorage.getItem("volume") ?? 1;
// On an iPhone only the buttons of the device change the volume.
audio.volume = 0.5;
const fixed = audio.volume !== 0.5;
volume.hidden = fixed;
volume.addEventListener("input", () => {
  localStorage.setItem("volume", volume.value);
  level();
});

export const loudness = () => Number(volume.value);

function level() {
  if (fixed) audio.muted = silent;
  else audio.volume = silent ? 0 : loudness();
  events.dispatchEvent(new Event("volume"));
}
level();

/** Let the channel go on without sound while something else is played. */
export function silence(on) {
  silent = on;
  level();
  // Some phones stop the channel when something else plays.
  if (!on && state.on && audio.paused) play(state.channel);
}
