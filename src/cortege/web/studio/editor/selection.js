// Which nodes of the open playlist are selected.

export class Selection {
  #ids = new Set();
  #anchor = null; // where a range begins
  #last = null; // the one chosen last

  get ids() {
    return this.#ids;
  }
  get size() {
    return this.#ids.size;
  }
  /** The node that was chosen last, or null. The searches go on from there. */
  get last() {
    return this.#last;
  }
  has = (id) => this.#ids.has(id);

  /** Select these nodes and no others. */
  set(ids) {
    this.#ids = new Set(ids);
    this.#anchor = this.#last = [...this.#ids].at(-1) ?? null;
  }

  /** A click on a node: "only" selects it alone, "toggle" adds it or takes it out, and
   * "range" selects everything from the click before to this one. order are the nodes that
   * can be selected, in the order of their rows. */
  choose(id, how, order) {
    if (how === "range" && this.#anchor) {
      const [from, to] = [order.indexOf(this.#anchor), order.indexOf(id)].sort((a, b) => a - b);
      this.#ids = new Set(order.slice(from, to + 1));
      this.#last = id;
    } else if (how === "toggle" && this.#ids.has(id)) {
      this.set([...this.#ids].filter((other) => other !== id));
    } else {
      this.set(how === "toggle" ? [...this.#ids, id] : [id]);
    }
  }

  /** Forget the nodes that a graph does not have. */
  prune(graph) {
    this.#ids = new Set([...this.#ids].filter(graph.has));
    if (!this.#ids.has(this.#last)) this.#last = null;
    if (!this.#ids.has(this.#anchor)) this.#anchor = this.#last;
  }
}
