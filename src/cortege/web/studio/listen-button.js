// The button to listen to a track on its own.

import { el } from "./common.js";
import { listen } from "./preview.js";

/** The button for an item, or null if it cannot be listened to. */
export function listenButton(item) {
  if (!item?.audible) return null;
  const button = el("button", { type: "button", class: "small", title: "Listen", "aria-label": `Listen to ${item.title}` }, "▶\ufe0e");
  button.onclick = () => listen(item.data);
  return button;
}
