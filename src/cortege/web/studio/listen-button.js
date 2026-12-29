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
  return button(item.ref, TRACK, "Listen", `Listen to ${item.title}`, [{ track: item.data, gain: item.gain() }]);
}

/** The button for the transition between two items, or null if there is nothing to hear. */
export function transitionButton(one, two) {
  if (!one?.audible || !two?.audible) return null;
  const text = `Listen to the transition to ${two.title}`;
  const made = button(`${one.ref}>${two.ref}`, TRANSITION, text, `${text} from ${one.title}`, [
    { track: one.data, gain: one.gain(two), from: -EDGE },
    { track: two.data, gain: two.gain(one), to: EDGE },
  ]);
  made.classList.add("transition");
  return made;
}

function button(key, path, title, label, parts) {
  const made = el("button", { type: "button", class: "small listen", title, "aria-label": label, "data-listen": key, "data-path": path });
  made.onclick = () => listen(key, parts);
  sign(made);
  return made;
}

function sign(made) {
  const { listen: key, path } = made.dataset;
  made.classList.toggle("on", isPlaying(key));
  made.replaceChildren(symbol(isPlaying(key) ? STOP : path));
}

events.addEventListener("change", () => document.querySelectorAll("[data-listen]").forEach(sign));
