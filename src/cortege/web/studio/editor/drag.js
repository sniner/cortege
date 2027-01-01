// Dragging, with pointer events so that it works with a finger as well.

import { $, el } from "../common.js";
import { Playlist, find } from "../items.js";
import { END, START } from "./graph.js";
import { fits } from "./move.js";

const HOLD = 500; // milliseconds until a press is a long one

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
  onList = () => null; // another playlist, on the page Playlists
  /** It was not moved. */
  click() {}
  hold = null; // what a long press does instead of a click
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
  drop(desk, target) {
    desk.whenLoaded(this.load, (refs) => desk.insert(target, refs));
  }
}

/** Nodes of the playlist (a set of ids) that get another place, there or in another
 * playlist. click is what to do if they are not moved. */
export class Moving extends Adding {
  constructor(draft, ids, click) {
    super(`${draft.title(ids)}${fateOf(draft.graph.fate(ids))}`, null);
    this.ids = ids;
    this.click = click;
    this.onList = (list) => (fits(draft, ids, list) ? "list" : null);
    this.onFork = (fork) => (ids.has(fork) ? null : "branch");
    this.onEdge = ({ s, t }) => {
      if (ids.size === 1 && ids.has(t) && draft.graph.before(t).length > 1) return "absorb";
      return ids.has(s) || ids.has(t) ? null : "edge";
    };
    const { onRow } = this;
    this.onRow = (row, where) => (ids.has(row) ? null : onRow(row, where));
  }
  drop(desk, target) {
    const { ids } = this;
    if (target.how === "list") return desk.moveTo(target.id, ids);
    desk.attempt((graph) => (target.how === "absorb"
      ? graph.absorb(target.edge.s, target.edge.t)
      : graph.without(ids).insert(target, graph.part(ids))));
    desk.select(ids);
    desk.reveal();
  }
}

/** What becomes of the branches among the nodes that are moved, see Graph.fate(). */
function fateOf({ branches, lined }) {
  if (branches) return lined ? ", some with their branches" : " with their branches";
  return lined ? ", one after the other" : "";
}

/** A finger on a row scrolls; it only moves the cover. */
export class Tapping extends Drag {
  static movable = false;
  constructor(click, hold) {
    super("");
    this.click = click;
    this.hold = hold;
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
  list: (_, { id }) => `to the end of ${find(Playlist.ref(id)).title}`,
};

/** The playlist at a point of the page Playlists as a place to drop something, or null.
 * Between the parts in a card there is none: it would be easy to hit the card by mistake. */
function listAt(drag, x, y) {
  const element = document.elementFromPoint(x, y)?.closest(".manage li, .parts");
  if (!element?.matches("li")) return null;
  const id = Number(element.dataset.playlist);
  const how = drag.onList(id);
  return how && { how, id, element };
}

/** Scroll the page Playlists while something for it is held near its upper or lower edge;
 * return whether it did. */
function scrollLists(drag, x, y) {
  const page = $("#playlists");
  if (page.hidden || !(drag instanceof Moving)) return false;
  const { left, right } = page.getBoundingClientRect();
  if (x < left || x > right) return false;
  const [top, bottom] = [$("header").offsetHeight, innerHeight - $("#player").offsetHeight];
  const before = scrollY;
  scrollBy(0, y < top + 50 ? -14 : y > bottom - 50 ? 14 : 0);
  return scrollY !== before;
}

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
      if (this.#drag?.hold) this.#wait(this.#drag);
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
    setInterval(() => {
      if (!this.#at) return;
      if (this.#view.scrollAt(...this.#at) || scrollLists(this.#drag, ...this.#at)) this.#aim();
    }, 16);
  }

  get active() {
    return this.#drag !== null;
  }

  /** See whether it becomes a long press. */
  #wait(drag) {
    setTimeout(() => {
      if (this.#drag !== drag) return; // released or moved
      this.#end(false);
      drag.hold();
    }, HOLD);
  }

  #move(event) {
    if (!this.#drag) return;
    // The menu of the right button can keep the release of the button to itself.
    if (!event.buttons) return this.#end(false);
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
    this.#mark(this.#view.target(this.#drag, ...this.#at) ?? listAt(this.#drag, ...this.#at));
    const hint = this.#target ? HINTS[this.#target.how](this.#desk.label, this.#target)
      : !this.#drag.refused && this.#view.onOverview(...this.#at) ? "drop it in the list beside this"
      : this.#drag.nowhere;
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
