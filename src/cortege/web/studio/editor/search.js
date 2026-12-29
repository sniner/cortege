// The search in the open playlist. It goes to the first match while the text is typed.

import { $, count, plain } from "../common.js";

export class Search {
  #desk;
  #field = $("#search input");
  #from = null; // the node at which the search begins
  #matches = new Set();

  constructor(desk) {
    this.#desk = desk;
    this.#field.onfocus = () => (this.#from = desk.selected);
    this.#field.oninput = () => {
      desk.draw();
      if (this.#matches.size) desk.goTo(desk.draft.graph.nearest(this.#matches, this.#from));
    };
    this.#field.onkeydown = (event) => {
      const step = { Enter: event.shiftKey ? -1 : 1, ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (step) this.#step(step);
      else if (event.key === "Escape") this.#leave();
      else return;
      event.preventDefault();
    };
    $("#search-up").onclick = () => this.#step(-1);
    $("#search-down").onclick = () => this.#step(1);
  }

  get active() {
    return document.activeElement === this.#field;
  }

  start() {
    this.#field.focus();
    this.#field.select();
  }

  clear() {
    this.#field.value = "";
    this.#from = null;
  }

  #leave() {
    this.clear();
    this.#field.blur();
    this.#desk.draw();
  }

  #step(by) {
    if (!this.#matches.size) return;
    this.#from = this.#desk.draft.graph.next(this.#matches, this.#desk.selected, by);
    this.#desk.goTo(this.#from);
  }

  /** Return the ids of the nodes that have every word of the text. */
  find(draft) {
    const words = plain(this.#field.value).split(/\s+/).filter(Boolean);
    const fits = (id) => {
      const text = plain(draft.item(id)?.words ?? "");
      return words.every((word) => text.includes(word));
    };
    this.#matches = new Set(words.length ? Object.keys(draft.graph.nodes).filter(fits) : []);
    $("#search").hidden = !draft.graph.size;
    for (const element of document.querySelectorAll("#search button, #search .dim")) element.hidden = !words.length;
    for (const button of document.querySelectorAll("#search button")) button.disabled = !this.#matches.size;
    $("#search .dim").textContent = this.#position();
    return this.#matches;
  }

  #position() {
    const { order } = this.#desk.draft.graph.layout();
    const matches = order.filter((id) => this.#matches.has(id));
    const place = matches.indexOf(this.#desk.selected) + 1;
    if (!matches.length) return "No match";
    return place ? `${place} of ${matches.length}` : count(matches.length, "match", "matches");
  }
}
