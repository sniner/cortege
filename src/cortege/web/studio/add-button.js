// The button that adds an item to the open playlist. It has a tick instead of the plus if the
// item is in there already.

import { el } from "./common.js";
import { desk } from "./editor/desk.js";
import { find } from "./items.js";
import { listenButton } from "./listen-button.js";

/** The buttons of an item outside of the playlist. */
export const tools = (item) => el("span", { class: "tools" }, listenButton(item), addButton(item));

function addButton(item) {
  const button = el("button", { type: "button", "data-add": item.ref });
  label(button, item, contents().has(item.ref));
  return button;
}

/** The references of everything in the open playlist, saved or not. */
const contents = () => new Set(Object.values(desk.draft?.graph.nodes ?? {}));

function label(button, { title }, inside) {
  button.className = inside ? "small added" : "small";
  button.textContent = inside ? "✓" : "+";
  button.title = inside ? "In the playlist already, click to add it again" : "Add to the playlist";
  button.setAttribute("aria-label", inside ? `${title} is in the playlist already, add it again` : `Add ${title} to the playlist`);
}

desk.addEventListener("edited", () => {
  const inside = contents();
  for (const button of document.querySelectorAll("[data-add]")) {
    const { add } = button.dataset;
    label(button, find(add), inside.has(add));
  }
});
