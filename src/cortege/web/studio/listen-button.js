// The buttons to listen to a track on its own, and to the transition from one track to the
// next. While that is playing, the button stops it.

import { events } from "../player.js";
import { el } from "./common.js";
import { isPlaying, listen } from "./preview.js";
import { symbol } from "./svg.js";

const EDGE = 15; // seconds of each track in a transition
const TRACK = "M4 2.5v9L11.5 7z";
const TRANSITION = "M1.5 3v8L7 7zM7.5 3v8L13 7z";
const STOP = "M3.5 3.5h7v7h-7z";

/** The button for an item, or null if it cannot be listened to. */
export function listenButton(item) {
  if (!item?.audible) return null;
  const [album, id] = [item.data.album.id, item.data.id].map(encodeURIComponent);
  return button(item.ref, TRACK, "Listen", `Listen to ${item.title}`, {
    address: `/api/albums/${album}/tracks/${id}/audio`,
    gain: item.gain(),
    parts: [{ track: item.data }],
  });
}

/** The button for the transition between two items, or null if there is nothing to hear. */
export function transitionButton(one, two) {
  if (!one?.audible || !two?.audible) return null;
  const text = `Listen to the transition to ${two.title}`;
  const made = button(`${one.ref}>${two.ref}`, TRANSITION, text, `${text} from ${one.title}`, {
    address: `/api/transition?${new URLSearchParams({ one: one.ref, two: two.ref, seconds: EDGE })}`,
    gain: 0, // the service has adjusted both
    parts: [{ track: one.data, to: Math.min(EDGE, one.length.average) }, { track: two.data }],
  });
  made.classList.add("transition");
  return made;
}

function button(key, path, title, label, sound) {
  const made = el("button", { type: "button", class: "small listen", title, "aria-label": label, "data-listen": key, "data-path": path });
  made.onclick = () => listen(key, sound);
  sign(made);
  return made;
}

function sign(made) {
  const { listen: key, path } = made.dataset;
  made.classList.toggle("on", isPlaying(key));
  made.replaceChildren(symbol(isPlaying(key) ? STOP : path));
}

events.addEventListener("change", () => document.querySelectorAll("[data-listen]").forEach(sign));
