// The whole playlist beside the list, small enough to fit: a bar for every track, or for
// several if there is no room for each, and a line where a branch goes past the tracks of
// another one. It takes the place of the scroll bar.

import { el } from "../common.js";

const MIN = 3; // pixels for a bar and the gap below it
const FRAME = 10; // pixels at least for the part in view
const LANES = 6; // columns; branches further to the right share the last one
const [MAIN, SIDE] = [12, 7]; // width of the first column and of the others, with the gap
const RANK = ["air", "found", "noted", "opens"]; // the first one gives a bar its color

/** Put tracks together until each bar has its height. A bar is for one lane:
 * { slot, lane, mark, off }. It is off, which is drawn faint, only if all of its tracks are;
 * otherwise those that are off do not count for its mark. */
export function bars(tracks, height) {
  const each = Math.max(1, Math.ceil((tracks.length * MIN) / Math.max(height, 1)));
  const found = new Map();
  tracks.forEach(({ lane, mark, off = false }, i) => {
    const bar = { slot: Math.floor(i / each), lane: Math.min(lane, LANES - 1), mark, off };
    const key = `${bar.slot} ${bar.lane}`;
    const before = found.get(key);
    if (!before || (before.off && !off)) found.set(key, bar);
    else if (off === before.off && mark && (!before.mark || RANK.indexOf(mark) < RANK.indexOf(before.mark))) before.mark = mark;
  });
  return { bars: [...found.values()], slots: tracks.length / each };
}

export class Overview {
  #area; // the list, which scrolls
  #node;
  #bars = el("div", { class: "bars" });
  #frame = el("div", { class: "frame" });
  #tracks = []; // { lane, mark, off, y }: y is the middle of the row in the list
  #lines = []; // { lane, off, from, to }: past the tracks from one up to another
  #grip = null; // while it is held: where the frame was taken, from its middle

  constructor(area, node) {
    this.#area = area;
    this.#node = node;
    node.append(this.#bars, this.#frame);
    area.addEventListener("scroll", () => this.#place(), { passive: true });
    new ResizeObserver(() => this.#draw()).observe(area);
    node.addEventListener("wheel", (e) => area.scrollBy(0, e.deltaY), { passive: true });
    node.addEventListener("pointerdown", (e) => this.#take(e));
    node.addEventListener("pointermove", (e) => this.#grip !== null && this.#move(e));
    for (const end of ["pointerup", "pointercancel"]) node.addEventListener(end, () => (this.#grip = null));
  }

  show(tracks, lines) {
    this.#tracks = tracks;
    this.#lines = lines;
    this.#draw();
  }

  #draw() {
    const area = this.#area;
    this.#node.hidden = !this.#tracks.length || area.scrollHeight <= area.clientHeight;
    if (this.#node.hidden) return;
    const { bars: found, slots } = bars(this.#tracks, this.#bars.clientHeight);
    const lanes = Math.max(1, ...[...found, ...this.#lines].map(({ lane }) => Math.min(lane, LANES - 1) + 1));
    this.#node.style.setProperty("--lanes", `${MAIN + (lanes - 1) * SIDE}px`);
    const left = (lane) => (lane ? MAIN + 1 + (Math.min(lane, LANES - 1) - 1) * SIDE : 0);
    const width = (lane) => (lane ? SIDE - 1 : MAIN);
    const part = (kind, off, x, top, height) => {
      const node = el("div", { class: kind });
      node.classList.toggle("off", off);
      Object.assign(node.style, { left: `${x}px`, top: `${top * 100}%`, height });
      return node;
    };
    const count = this.#tracks.length;
    this.#bars.replaceChildren(
      ...this.#lines.map(({ lane, off, from, to }) =>
        part("line", off, left(lane) + width(lane) / 2 - 1, from / count, `${((to - from) / count) * 100}%`)),
      ...found.map(({ slot, lane, mark, off }) => {
        const bar = part(mark ?? "", off, left(lane), slot / slots, `calc(${100 / slots}% - 1px)`);
        bar.style.width = `${width(lane)}px`;
        return bar;
      }));
    this.#place();
  }

  /** Put the frame around the part that is in view. */
  #place() {
    if (this.#node.hidden) return;
    const { scrollTop, clientHeight } = this.#area;
    const height = this.#bars.clientHeight;
    const scale = height / this.#tracks.length;
    const [from, to] = [this.#index(scrollTop) * scale, this.#index(scrollTop + clientHeight) * scale];
    const size = Math.max(to - from, FRAME);
    const top = Math.min(Math.max((from + to - size) / 2, 0), height - size);
    this.#frame.style.top = `${top}px`;
    this.#frame.style.height = `${size}px`;
  }

  /** Which track is at a height of the list. The middle of the first one is 0.5. */
  #index(y) {
    const tracks = this.#tracks;
    let [low, high] = [0, tracks.length];
    while (low < high) {
      const middle = (low + high) >> 1;
      if (tracks[middle].y <= y) low = middle + 1;
      else high = middle;
    }
    if (low === 0) return 0;
    if (low === tracks.length) return low;
    const [a, b] = [tracks[low - 1].y, tracks[low].y];
    return low - 0.5 + (y - a) / (b - a);
  }

  /** The height in the list of a place between two tracks, the reverse of #index(). */
  #height(index) {
    const at = Math.min(Math.max(index - 0.5, 0), this.#tracks.length - 1);
    const [a, b] = [this.#tracks[Math.floor(at)].y, this.#tracks[Math.ceil(at)].y];
    return a + (b - a) * (at % 1);
  }

  /** Whether a point of the window is on the bar. */
  covers(px, py) {
    if (this.#node.hidden) return false;
    const { left, right, top, bottom } = this.#node.getBoundingClientRect();
    return px >= left && px <= right && py >= top && py <= bottom;
  }

  /** Scroll the list so that what the bar has at a height of the window is at the same
   * height in the list: something that is dragged only has to go sideways from there. */
  bring(py) {
    const { top, height } = this.#bars.getBoundingClientRect();
    const index = ((py - top) / height) * this.#tracks.length;
    this.#area.scrollTop = this.#height(index) - (py - this.#area.getBoundingClientRect().top);
  }

  #take(event) {
    if (event.button) return;
    event.preventDefault();
    event.stopPropagation();
    this.#node.setPointerCapture(event.pointerId);
    const { top, bottom } = this.#frame.getBoundingClientRect();
    const inside = event.clientY >= top && event.clientY <= bottom;
    this.#grip = inside ? event.clientY - (top + bottom) / 2 : 0;
    if (!inside) this.#move(event);
  }

  #move(event) {
    const { top, height } = this.#bars.getBoundingClientRect();
    const index = ((event.clientY - this.#grip - top) / height) * this.#tracks.length;
    this.#area.scrollTop = this.#height(index) - this.#area.clientHeight / 2;
  }
}
