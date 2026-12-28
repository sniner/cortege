// Dragging, with pointer events so that it works with a finger as well.

import { $, el } from "../common.js";
import { END, START } from "./graph.js";

/** Something that is dragged. The on... methods return how it would be dropped there, or null. */
class Drag {
  static movable = true;
  refused = false;
  constructor(text, nowhere = "not here") {
    this.text = text;
    this.nowhere = nowhere; // what is shown where it cannot be dropped
  }
  onFork = () => null;
  onRow = () => null;
  onEdge = () => null;
  onRest = () => null; // below the last row
  /** It was not moved. */
  click() {}
  drop() {}
}

/** Something that can be dropped nowhere, with the reason. */
export class Refused extends Drag {
  refused = true;
}

/** Items from outside. load() returns their references, or a promise of them. */
export class Adding extends Drag {
  constructor(text, load) {
    super(text);
    this.load = load;
  }
  onFork = () => "branch";
  onEdge = () => "edge";
  onRest = () => "before";
  onRow = (id, { right, upper }) => {
    if (id === START) return "after";
    if (id === END) return "before";
    return right ? "beside" : upper ? "before" : "after";
  };
  async drop(desk, target) {
    desk.insert(target, await this.load());
  }
}

/** A node of the playlist that gets another place. */
export class Moving extends Adding {
  constructor(text, id, graph) {
    super(text, null);
    this.id = id;
    this.onFork = (fork) => (fork === id ? null : "branch");
    this.onEdge = ({ s, t }) => {
      if (t === id && graph.before(id).length > 1) return "absorb";
      return s === id || t === id ? null : "edge";
    };
    const { onRow } = this;
    this.onRow = (row, where) => (row === id ? null : onRow(row, where));
  }
  click(desk) {
    desk.activate(this.id);
  }
  drop(desk, target) {
    const { id } = this;
    desk.attempt((graph) => (target.how === "absorb"
      ? graph.absorb(target.edge.s, id)
      : graph.remove(id).insert(target, id, graph.nodes[id])));
    desk.select(id);
  }
}

/** A finger on a row scrolls; it only moves the cover. */
export class Tapping extends Drag {
  static movable = false;
  constructor(id) {
    super("");
    this.id = id;
  }
  click(desk) {
    desk.activate(this.id);
  }
}

/** A new branch, from a node to the one where it is dropped. */
export class Linking extends Drag {
  constructor(text, from) {
    super(text);
    this.from = from;
    this.onRow = (id) => (id === from ? null : "connect");
  }
  click(desk) {
    desk.chooseLink(this.from);
  }
  drop(desk, { id }) {
    desk.attempt((graph) => graph.connect(this.from, id));
  }
}

/** The end of a branch. */
export class Ending extends Drag {
  constructor(text, edge) {
    super(text);
    this.edge = edge;
    this.onRow = (id) => (id === edge.t ? null : "redirect");
  }
  click(desk) {
    desk.chooseEnd(this.edge);
  }
  drop(desk, { id }) {
    desk.attempt((graph) => graph.redirect(this.edge.s, this.edge.t, id));
  }
}

const HINTS = {
  before: (label, { id }) => (id === END ? "at the end" : `before ${label(id)}`),
  after: (label, { id }) => (id === START ? "at the beginning" : `after ${label(id)}`),
  beside: (label, { id }) => `as an alternative to ${label(id)}`,
  absorb: () => "only in this branch",
  edge: (label, { edge }) => `at the beginning of the branch to ${label(edge.t)}`,
  branch: (label, { id }) => `new branch after ${label(id)}`,
  redirect: (label, { id }) => `ends at ${label(id)}`,
  connect: (label, { id }) => `new branch to ${label(id)}`,
};

/** Follows the pointer. begin(event) returns the Drag that starts there, or null. */
export class DragControl {
  #desk;
  #view;
  #drag = null;
  #start = null; // where it began
  #at = null; // where it is, once it moves
  #target = null;
  #moved = false; // the click at the end must not follow a link

  constructor(desk, view, begin) {
    this.#desk = desk;
    this.#view = view;
    document.addEventListener("pointerdown", (e) => {
      this.#moved = false;
      this.#start = [e.clientX, e.clientY];
      this.#drag = e.button ? null : begin(e);
    });
    document.addEventListener("pointermove", (e) => this.#move(e));
    document.addEventListener("pointerup", () => this.#end(true));
    document.addEventListener("pointercancel", () => this.#end(false));
    document.addEventListener("click", (e) => {
      if (!this.#moved) return;
      this.#moved = false;
      e.preventDefault();
      e.stopPropagation();
    }, true);
    setInterval(() => this.#at && this.#view.scrollAt(...this.#at) && this.#aim(), 16);
  }

  get active() {
    return this.#drag !== null;
  }

  #move(event) {
    if (!this.#drag) return;
    const { clientX: px, clientY: py } = event;
    if (!this.#at) {
      if (Math.hypot(px - this.#start[0], py - this.#start[1]) < 6) return;
      if (!this.#drag.constructor.movable) return (this.#drag = null);
      document.body.classList.add("dragging");
      document.body.classList.toggle("refused", this.#drag.refused);
      $("#ghost").hidden = false;
    }
    event.preventDefault();
    this.#at = [px, py];
    $("#ghost").style.translate = px > innerWidth - 300
      ? `calc(${px - 14}px - 100%) ${py + 10}px`
      : `${px + 14}px ${py + 10}px`;
    this.#aim();
  }

  #aim() {
    this.#mark(this.#view.target(this.#drag, ...this.#at));
    const hint = this.#target ? HINTS[this.#target.how](this.#desk.label, this.#target) : this.#drag.nowhere;
    $("#ghost").replaceChildren(this.#drag.text, el("b", {}, hint));
  }

  #mark(target) {
    this.#target?.element.classList.remove(`drop-${this.#target.how}`);
    target?.element.classList.add(`drop-${target.how}`);
    this.#target = target;
  }

  #end(done) {
    const [drag, target, moved] = [this.#drag, this.#target, this.#at !== null];
    this.#mark(null);
    this.#drag = this.#at = null;
    $("#ghost").hidden = true;
    document.body.classList.remove("dragging", "refused");
    if (!drag) return;
    this.#moved = moved;
    if (!done) return;
    if (!moved) drag.click(this.#desk);
    else if (target) drag.drop(this.#desk, target);
  }
}
