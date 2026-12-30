// The checks of the open playlist: how many places are worth a look, with a button that goes
// from one to the next.

import { $ } from "../common.js";
import { check, places, shares } from "./rules.js";

export class Checks {
  #desk;
  #places = new Set(); // the first node of each

  constructor(desk) {
    this.#desk = desk;
    $("#to-check").onclick = () => desk.goTo(desk.draft.graph.next(this.#places, desk.selected));
  }

  /** Return what the drawing shows of it. */
  find(draft) {
    const { graph, item } = draft;
    const notes = check(graph, item);
    this.#places = places(graph, notes);
    const at = [...this.#places].indexOf(this.#desk.selected) + 1;
    $("#to-check").hidden = !this.#places.size;
    $("#to-check span").textContent = `${at ? `${at} of ` : ""}${this.#places.size} to check`;
    return { notes, shares: shares(graph, item) };
  }
}
