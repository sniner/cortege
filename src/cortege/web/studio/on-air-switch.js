// The switch that puts a playlist on air. There is one in the list and one in the editor.

import { el, send, toast } from "./common.js";

/** Tells "change" when the playlist has been put on air or taken off. */
export const air = new EventTarget();

export class OnAirSwitch {
  #box = el("input", { type: "checkbox", role: "switch" });
  #playlist;

  /** before() runs before the playlist goes on air; if it returns false, it does not. */
  constructor(before = () => true) {
    this.element = el("label", { class: "switch" }, this.#box, "On air");
    this.#box.addEventListener("change", () => this.#set(this.#box.checked, before));
  }

  show({ id, name, on }) {
    this.#playlist = { id, name };
    this.#box.checked = on;
    this.element.classList.toggle("on", on);
  }

  async #set(on, before) {
    const { id, name } = this.#playlist;
    this.#box.disabled = true;
    try {
      if (on && !await before()) throw new Error("it could not be saved");
      await send("PUT", `/api/playlists/${id}/on-air`, { on });
      this.show({ id, name, on });
      toast(on ? `${name} is on air.` : `${name} is off air.`);
    } catch (e) {
      this.#box.checked = !on;
      toast(`Not changed: ${e.message}.`);
    }
    this.#box.disabled = false;
    air.dispatchEvent(new Event("change"));
  }
}
