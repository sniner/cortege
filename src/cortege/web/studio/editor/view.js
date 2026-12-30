// Draws the graph of a playlist: tracks as covers on lines, and a circle at the beginning of
// each branch that shows how often it is chosen. It also knows what is under the pointer.

import { count, el } from "../common.js";
import { length } from "../items.js";
import { listenButton, transitionButton } from "../listen-button.js";
import { svg, symbol } from "../svg.js";
import { END, START } from "./graph.js";
import { Overview } from "./overview.js";

const COLORS = ["#4a7fb5", "#c0713a", "#5b9a5b", "#a35c9e", "#b59a2e", "#3f9c97", "#b84f5c", "#7b74c4"];
const ROW = 42;
const GAP = 20;
const FORK = 34;
const LANE = 42;
// A line that goes on and one that leaves it to the right.
const BRANCH = "M4.5 2v10M4.5 3.5c0 4.5 5 3 5 8.5";
// Its counterpart: a line that joins another one from the right.
const JOIN = "M4.5 2v10M9.5 2c0 5.5-5 4-5 8.5";

const x = (lane) => lane * LANE + LANE / 2;
const color = (lane) => COLORS[lane % COLORS.length];
const isMark = (id) => id === START || id === END;
const same = (a, b) => Boolean(a && b) && a.s === b.s && a.t === b.t;

export const percent = (p) => (p > 0 && p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);

/** A transmitter in the corner of the cover, where it takes no room from the title. With it,
 * the row does not depend on the color alone. */
function playingMark() {
  const mark = el("span", { class: "playing", role: "img", title: "On air now", "aria-label": "On air now" });
  mark.append(symbol("M7 5.2v.1M7 8v5M4.7 2.9a3.4 3.4 0 0 0 0 4.7M9.3 2.9a3.4 3.4 0 0 1 0 4.7M2.6 1a6.1 6.1 0 0 0 0 8.5M11.4 1a6.1 6.1 0 0 1 0 8.5"));
  return mark;
}

/** On the edge of the row, where it takes no room from the title. With it, a note does not
 * depend on the color alone. */
function noteMark() {
  const mark = el("span", { class: "note", role: "img", "aria-label": "To check" });
  mark.append(symbol("M7 2 12.7 12H1.3ZM7 5.8v2.6M7 10.2v.1"));
  return mark;
}

/** Styles are set through the DOM, as the policy of the page demands. */
function styled(node, style) {
  for (const [name, value] of Object.entries(style)) node.style.setProperty(name, value);
  return node;
}

export class GraphView {
  #area; // scrolls
  #canvas;
  #lines;
  #rows;
  #places = []; // where something can be dropped: { kind: "fork" | "row" | "edge", id or edge, element }
  #draft = null;
  #overview;
  #state = {};
  #top = 0;
  #arriving = false; // what is dragged comes from the overview and is still near an edge

  constructor(area, overview) {
    this.#area = area;
    this.#overview = new Overview(area, overview);
    this.#canvas = area.querySelector("#canvas");
    this.#lines = area.querySelector("#lines");
    this.#rows = area.querySelector("#rows");
  }

  /** state: selected are the ids that are, found those of the search, playing is the id of one,
   * notes and shares are from the checks, path is a round to show, from the node for which a
   * target is being chosen, linking whether that is for a new branch, ending the edge whose end
   * is being moved, factoring the edge whose factor is being set. */
  draw(draft, state) {
    this.#draft = draft;
    this.#state = state;
    const { graph } = draft;
    const { order, edges, width } = graph.layout();
    const chances = graph.chances();
    const steps = new Set(state.path?.slice(1).map((id, i) => `${state.path[i]}>${id}`));
    const targets = state.from ? new Set(graph.targets(state.from)) : null;
    const onPath = state.path && new Set(state.path);
    const view = {
      left: `${width * LANE + 4}px`,
      targets,
      out: (id) => (targets ? id !== state.from && !targets.has(id) : Boolean(onPath) && !onPath.has(id)),
      off: (e) => Boolean(state.path) && !steps.has(`${e.s}>${e.t}`),
      middle: new Map(), // of the rows
      forks: new Map(), // of the circles below a row
      elements: [],
      forkPlaces: [], // lie between the rows, so they are looked at first
      rowPlaces: [],
    };
    this.#top = 0;
    const outs = Map.groupBy(edges, (e) => e.s);
    for (const id of order) {
      this.#node(view, id, chances.get(id));
      const ways = outs.get(id) ?? [];
      if (ways.length > 1) this.#fork(view, id, ways);
      this.#top += GAP;
    }
    this.#lines.replaceChildren(...edges.map((e) => this.#edge(view, e)));
    this.#rows.replaceChildren(...view.elements);
    this.#places = [...view.forkPlaces, ...view.rowPlaces];
    this.#canvas.style.height = `${this.#top}px`;
    const { lane } = graph.layout();
    const tracks = order.filter((id) => !isMark(id));
    const at = new Map([[START, -1], ...tracks.map((id, i) => [id, i]), [END, tracks.length]]);
    this.#overview.show(
      tracks.map((id) => ({ lane: lane.get(id), mark: this.#mark(id), off: view.out(id), y: view.middle.get(id) })),
      edges.map((e) => ({ lane: e.lane, off: view.off(e), from: at.get(e.s) + 1, to: at.get(e.t) })).filter(({ from, to }) => to > from));
  }

  /** What the overview shows of a track. */
  #mark(id) {
    const { playing, found, notes } = this.#state;
    return id === playing ? "air" : found.has(id) ? "found" : notes.has(id) ? "noted"
      : this.#draft.item(id)?.opens ? "opens" : null;
  }

  #node(view, id, chance) {
    const lane = this.#draft.graph.layout().lane.get(id);
    const middle = this.#top + ROW / 2;
    view.middle.set(id, middle);
    const at = { left: `${x(lane)}px`, "--c": color(lane) };
    const { targets } = view;

    const row = styled(this.#row(id, chance), { top: `${this.#top}px`, left: view.left, "--c": color(lane) });
    row.classList.toggle("target", Boolean(targets?.has(id)));
    row.classList.toggle("on-air", id === this.#state.playing);
    const tile = isMark(id) ? el("div", { class: "end" })
      : this.#draft.item(id)?.picture() ?? el("span", { class: "cover" }, "?");
    styled(tile, { ...at, top: `${middle}px` });
    if (!isMark(id)) tile.dataset.id = id;
    if (id === this.#state.playing) tile.append(playingMark());
    for (const element of [row, tile]) element.classList.toggle("off", view.out(id));
    view.elements.push(row, tile);
    view.rowPlaces.push({ kind: "row", id, element: row });

    if (id !== END) {
      const on = this.#state.linking && this.#state.from === id;
      const fork = el("div", { class: on ? "out on" : "out", "data-fork": id,
        title: "New branch: drop a track here, or click and choose one" }, symbol(BRANCH));
      view.elements.push(styled(fork, { ...at, top: `${this.#top + ROW + GAP / 2 - 1}px` }));
      view.forkPlaces.push({ kind: "fork", id, element: fork });
    }
    this.#top += ROW;
  }

  #row(id, chance) {
    const { selected, found, notes, shares } = this.#state;
    const row = el("div", { class: isMark(id) ? "row mark" : "row", "data-id": id });
    row.classList.toggle("selected", selected.has(id));
    row.classList.toggle("found", found.has(id));
    const share = chance < 0.9995 ? el("span", { class: "num" }, percent(chance)) : null;
    if (isMark(id)) {
      row.append(el("div", { class: "text" }, id === START ? "Start" : "End"), ...(share ? [share] : []));
      return row;
    }
    const item = this.#draft.item(id);
    const reasons = [...(notes.get(id) ?? [])];
    const part = shares.get(id);
    row.title = [item?.hint, length(item), part ? `${part.artist}: ${part.tracks} of ${count(part.of, "track")}` : null, ...reasons]
      .filter(Boolean).join("\n");
    row.classList.toggle("noted", reasons.length > 0);
    row.classList.toggle("missing", item?.missing ?? true);
    row.classList.toggle("opens", item?.opens ?? false);
    // Where branches begin, each has a button of its own beside its share.
    const ways = this.#draft.graph.after(id);
    const removable = (selected.size === 1 && selected.has(id)) || item?.opens;
    row.append(...[
      el("div", { class: "text" }, item?.title ?? "Unknown track", " ", el("span", { class: "dim" }, item?.subtitle ?? "")),
      reasons.length ? noteMark() : null,
      item?.missing ? el("span", { class: "num" }, "missing") : null,
      share,
      el("span", { class: "num length" }, length(item)),
      listenButton(item),
      ways.length === 1 ? this.#transition(id, ways[0].t) : null,
      removable ? el("button", { type: "button", class: "small", "data-remove": id,
        title: "Remove from this playlist", "aria-label": `Remove ${item?.title} from this playlist` }, "×") : null,
      part ? styled(el("span", { class: "part" }), { width: `${part.fill * 100}%` }) : null,
    ].filter(Boolean));
    return row;
  }

  /** The circles and shares of the branches that begin after a node. */
  #fork(view, id, ways) {
    this.#top += GAP;
    const middle = this.#top + FORK / 2;
    view.forks.set(id, middle);
    const total = ways.reduce((sum, e) => sum + e.w, 0);
    const shares = styled(el("div", { class: "shares" }), { top: `${this.#top}px`, left: view.left });
    for (const e of ways) {
      const share = percent(e.w / total);
      const style = { "--c": color(e.lane), "--p": `${(e.w / total) * 100}%` };
      const title = `${share} for ${this.#label(e.t)}, factor ${e.w}`;
      const attributes = { type: "button", title, "data-s": e.s, "data-t": e.t };
      const pie = el("button", { ...attributes, class: "pie", "aria-label": title });
      const text = el("button", { ...attributes, class: "share" }, share);
      styled(pie, { ...style, top: `${middle}px`, left: `${x(e.lane)}px` });
      styled(text, style);
      pie.classList.toggle("open", same(this.#state.factoring, e));
      for (const element of [pie, text]) {
        element.classList.toggle("off", view.off(e));
        view.rowPlaces.push({ kind: "edge", edge: e, element });
      }
      shares.append(...[text, this.#transition(e.s, e.t)].filter(Boolean));
      view.elements.push(pie);
    }
    view.elements.push(shares);
    this.#top += FORK;
  }

  #transition(from, to) {
    return transitionButton(this.#draft.item(from), this.#draft.item(to), this.#draft.blend);
  }

  #label(id) {
    return id === END ? "End" : this.#draft.item(id)?.title ?? "Unknown track";
  }

  #edge(view, e) {
    const { lane } = this.#draft.graph.layout();
    const [x1, y1, x2, y2] = [x(lane.get(e.s)), view.middle.get(e.s), x(lane.get(e.t)), view.middle.get(e.t)];
    const own = x(e.lane);
    const below = view.forks.get(e.s) ?? y1 + (ROW + GAP) / 2 + 4; // where the edge has reached its lane
    const mid = (y1 + below) / 2;
    const d = `M${x1} ${y1}`
      + (own === x1 ? "" : `C${x1} ${mid + 10} ${own} ${mid} ${own} ${below}`)
      + (own === x2
        ? `L${x2} ${y2}`
        : `L${own} ${y2 - 8}C${own} ${y2 + 6} ${own - 12} ${y2 + 4} ${x2} ${y2 + 4}`);
    if (own !== x2) {
      const join = el("div", { class: same(this.#state.ending, e) ? "out join on" : "out join", "data-s": e.s, "data-t": e.t,
        title: "End of the branch: drag it to another track, or click it and then the track" }, symbol(JOIN));
      view.elements.push(styled(join, { left: `${own}px`, top: `${y2 - 5}px`, "--c": color(e.lane) }));
    }
    const line = svg("path", { d, stroke: color(e.lane) });
    if (view.off(e)) line.setAttribute("class", "off");
    return line;
  }

  /** Where a drag would be dropped at a point of the window: a place with how, or null. */
  target(drag, px, py) {
    const area = this.#area.getBoundingClientRect();
    if (px < area.left || px > area.right || py < area.top || py > area.bottom) return null;
    const found = (place, how) => (how ? { ...place, how } : null);
    for (const p of this.#places) {
      const r = p.element.getBoundingClientRect();
      if (p.kind === "fork") {
        const near = Math.abs(px - (r.left + r.right) / 2) < 16 && Math.abs(py - (r.top + r.bottom) / 2) < 12;
        if (near && drag.onFork(p.id)) return found(p, drag.onFork(p.id));
        continue;
      }
      if (py < r.top - GAP / 2 || py > r.bottom + GAP / 2 || px > r.right + 40) continue;
      if (p.kind === "row") {
        return found(p, drag.onRow(p.id, { right: px > r.left + r.width * 0.67, upper: py < r.top + r.height / 2 }));
      }
      if (px >= r.left - 10 && px <= r.right + 10) return found(p, drag.onEdge(p.edge));
    }
    const end = this.#places.find((p) => p.id === END);
    return end && py > end.element.getBoundingClientRect().bottom ? found(end, drag.onRest()) : null;
  }

  /** Whether a point of the window is on the overview, where nothing can be dropped. */
  onOverview = (px, py) => this.#overview.covers(px, py);

  /** Scroll while something is held on the overview, or near the upper or lower edge;
   * return whether it did. */
  scrollAt(px, py) {
    if (this.onOverview(px, py)) {
      const before = this.#area.scrollTop;
      this.#overview.bring(py);
      this.#arriving = true;
      return this.#area.scrollTop !== before;
    }
    const area = this.#area.getBoundingClientRect();
    if (px < area.left || px > area.right) return false;
    const by = py < area.top + 50 ? -14 : py > area.bottom - 50 ? 14 : 0;
    // The place chosen on the overview would be gone before it is reached.
    if (this.#arriving && by) return false;
    this.#arriving = false;
    this.#area.scrollTop += by;
    return by !== 0;
  }

  reveal(id) {
    this.#rows.querySelector(`.row[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
  }

  /** Scroll a row to the middle if it is out of view. Unlike scrollIntoView() this does
   * not scroll the page. */
  center(id) {
    const row = this.#rows.querySelector(`.row[data-id="${CSS.escape(id)}"]`)?.getBoundingClientRect();
    if (!row) return;
    const area = this.#area.getBoundingClientRect();
    if (row.top >= area.top && row.bottom <= area.bottom) return;
    this.#area.scrollTop += (row.top + row.bottom - area.top - area.bottom) / 2;
  }

  toTop() {
    this.#area.scrollTop = 0;
  }

  /** The open circle, for the panel with the factor. */
  get openCircle() {
    return this.#rows.querySelector(".pie.open");
  }
  get width() {
    return this.#canvas.offsetWidth;
  }
}
