// The panel that sets how often a branch is chosen. It sits below the circle of the branch.

import { $, toast } from "../common.js";
import { percent } from "./view.js";

const WIDTH = 330;

export class FactorPanel {
  #desk;
  #edge = null; // { s, t }
  #before = null; // the graph before the slider was moved

  constructor(desk) {
    this.#desk = desk;
    $("#slider").oninput = () => this.#set($("#slider").valueAsNumber);
    $("#slider").onchange = () => this.#finish($("#slider").valueAsNumber);
    $("#exact").onchange = () => {
      $("#exact").blur();
      this.#finish($("#exact").valueAsNumber);
    };
    $("#cut").onclick = () => {
      const { s, t } = this.#edge;
      desk.attempt((graph) => graph.cut(s, t));
    };
  }

  get edge() {
    return this.#edge;
  }

  toggle(edge) {
    const open = this.#edge?.s === edge.s && this.#edge.t === edge.t;
    this.#edge = open ? null : edge;
    this.#before = this.#desk.draft.graph;
  }

  close() {
    this.#edge = null;
  }

  #set(weight) {
    if (!(weight >= 0.01 && weight <= 1)) return false;
    const { draft } = this.#desk;
    draft.graph = draft.graph.setWeight(this.#edge.s, this.#edge.t, weight);
    this.#desk.draw();
    return true;
  }

  #finish(weight) {
    if (!this.#set(weight)) toast("The factor has to be between 0.01 and 1.");
    const { draft } = this.#desk;
    if (draft.graph !== this.#before) draft.change(draft.graph, this.#before);
    this.#before = draft.graph;
    this.#desk.draw();
  }

  /** The panel survives a redraw, so the slider can be dragged while the circles follow. */
  draw(view) {
    const { graph } = this.#desk.draft;
    const edge = this.#edge && graph.edge(this.#edge.s, this.#edge.t);
    const circle = view.openCircle;
    const panel = $("#factor");
    panel.hidden = !edge || !circle;
    if (panel.hidden) return this.close();
    const total = graph.after(edge.s).reduce((sum, e) => sum + e.w, 0);
    const left = Math.min(parseFloat(circle.style.left) - 16, view.width - WIDTH);
    panel.style.top = `${parseFloat(circle.style.top) + 20}px`;
    panel.style.left = `${Math.max(0, left)}px`;
    panel.style.setProperty("--c", circle.style.getPropertyValue("--c"));
    $("#target").textContent = `→ ${this.#desk.label(edge.t)}`;
    $("#slider").value = edge.w;
    if (document.activeElement !== $("#exact")) $("#exact").value = edge.w;
    $("#percent").textContent = percent(edge.w / total);
  }
}
