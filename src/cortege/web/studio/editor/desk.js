// The desk: the playlist being edited, beside the library. It connects the draft, its
// drawing, dragging and the buttons.

import { $, count, duration, el, get, toast } from "../common.js";
import { Playlist, find, remember, tracksOf } from "../items.js";
import { Checks } from "./checks.js";
import { Draft } from "./draft.js";
import { Adding, DragControl, Ending, Linking, Moving, Refused, Tapping } from "./drag.js";
import { FactorPanel } from "./factor.js";
import { END, START } from "./graph.js";
import { OnAir } from "./on-air.js";
import { Search } from "./search.js";
import { GraphView } from "./view.js";

const PLACE = "desk"; // in the storage of the browser
const NONE = { length: { shortest: 0, average: 0, longest: 0 } };

/** Tells "changed" when another playlist is opened or none, "edited" when the open one has
 * other content, and "saved". */
class Desk extends EventTarget {
  draft = null;
  #drawn = null; // the graph as last seen
  #trail = []; // the playlists this one was opened from: { id, name, node }, node only if known
  #view = new GraphView($("#graph"));
  #factor = new FactorPanel(this);
  #drag = new DragControl(this, this.#view, (event) => this.#begin(event));
  #onAir = new OnAir(this);
  #search = new Search(this);
  #checks = new Checks(this);
  #selected = null; // id
  #path = null; // a round chosen by chance
  #linking = null; // the node after which a new branch is to start
  #ending = null; // the edge of the branch whose end is being moved

  constructor() {
    super();
    this.#buttons();
    document.addEventListener("click", (event) => this.#click(event));
    document.addEventListener("keydown", (event) => this.#key(event));
    document.addEventListener("dragstart", (event) => {
      if (this.visible && event.target.closest?.("[data-ref], [data-album], #graph")) event.preventDefault();
    });
    addEventListener("pagehide", () => this.#keep());
  }

  get visible() {
    return !$("#desk").hidden;
  }
  /** The playlist that was opened first, if the one shown was opened from it. */
  get root() {
    return this.#trail[0]?.id ?? this.draft?.id ?? null;
  }
  /** The id of the selected node, or null. */
  get selected() {
    return this.#selected;
  }
  get busy() {
    return this.#drag.active || this.#factor.edge !== null;
  }

  // Opening and closing

  async open(id, trail = []) {
    this.#keep();
    const draft = await Draft.open(id);
    this.draft = draft;
    this.#trail = trail;
    this.#selected = null;
    this.#search.clear();
    this.#settle();
    localStorage.setItem(PLACE, JSON.stringify({ id, trail }));
    this.#naming(false);
    $("#conflict").hidden = !(draft.dirty && await draft.isOutdated());
    this.#show();
    this.draw();
    this.#view.toTop();
    this.#onAir.watch();
    this.dispatchEvent(new Event("changed"));
  }

  /** Open a playlist that is in this one. */
  async #enter(node) {
    const { id, name } = this.draft;
    await this.open(Playlist.id(this.draft.graph.nodes[node]), [...this.#trail, { id, name, node }]);
  }

  /** Go back to a playlist of the trail. */
  async #leave(depth) {
    const { id, node } = this.#trail[depth];
    const left = Playlist.ref(this.#trail[depth + 1]?.id ?? this.draft.id);
    await this.open(id, this.#trail.slice(0, depth));
    const { graph } = this.draft;
    const place = graph.has(node) ? node : Object.keys(graph.nodes).find((n) => graph.nodes[n] === left);
    if (place) this.goTo(place);
  }

  /** Open a playlist and select a track in it. If the track is in it more than once,
   * every further call goes on to the next place. */
  locate(id, ref) {
    return this.#open(async () => {
      if (this.draft?.id !== id) await this.open(id);
      const { graph } = this.draft;
      const places = graph.layout().order.filter((node) => graph.nodes[node] === ref);
      if (!places.length) return toast("The track is not in the unsaved version of this playlist.");
      const node = places[(places.indexOf(this.#selected) + 1) % places.length];
      this.goTo(node);
    });
  }

  async restore() {
    try {
      const { id, trail } = JSON.parse(localStorage.getItem(PLACE)) ?? {};
      if (id) await this.open(id, trail);
    } catch {
      localStorage.removeItem(PLACE);
    }
  }

  /** The playlist has been deleted. */
  forget(id) {
    if (this.draft?.id === id) {
      this.draft.abandon();
      this.#close();
    }
    Draft.drop(id);
  }

  #close() {
    this.draft = null;
    this.#trail = [];
    this.#settle();
    localStorage.removeItem(PLACE);
    this.#show();
    this.draw();
    this.dispatchEvent(new Event("changed"));
  }

  #show() {
    $("#desk").hidden = !this.draft;
    document.body.classList.toggle("with-desk", this.visible);
  }

  #keep() {
    try {
      this.draft?.keep();
    } catch {
      toast("The browser cannot keep the unsaved changes, save them soon.");
    }
  }

  /** Return whether it was saved. */
  async save(store = (draft) => draft.save()) {
    const { draft } = this;
    if (!draft) return false;
    let saved = false;
    $("#save").disabled = true;
    try {
      await store(draft);
      saved = true;
      $("#conflict").hidden = true;
      toast(this.#onAir.node ? "Saved. The channel goes on with it after the current track." : "Saved.");
      this.dispatchEvent(new Event("saved"));
    } catch (e) {
      if (e.status === 409 && e.message.includes("elsewhere")) $("#conflict").hidden = false;
      else toast(`Not saved: ${e.message}.`);
    }
    if (this.draft !== draft) return saved;
    this.draw();
    return saved;
  }

  // Changing

  label = (id) => (id === START ? "Start" : id === END ? "End" : this.draft.item(id)?.title ?? "Unknown track");

  /** End whatever was being chosen. */
  #settle() {
    this.#path = this.#linking = this.#ending = null;
    this.#factor.close();
    toast(null);
  }

  /** change(graph) returns the new graph or throws an Error with the reason why not. */
  attempt(change) {
    try {
      this.draft.change(change(this.draft.graph));
      this.#settle();
    } catch (e) {
      toast(e.message);
    }
    this.draw();
  }

  insert(place, refs) {
    if (!refs.length) return toast("There is no track that can be added.");
    const refused = refs.map(find).find((item) => this.#refusal(item));
    if (refused) return toast(`${refused.title} ${this.#refusal(refused)}.`);
    this.#selected = this.draft.insert(place, refs);
    this.#settle();
    this.draw();
    this.#view.reveal(this.#selected);
  }

  /** Why an item cannot be part of this playlist, or null if it can. */
  #refusal(item) {
    if (!(item instanceof Playlist) || !item.contains(this.draft.id)) return null;
    return item.data.id === this.draft.id ? "cannot be part of itself" : `contains ${this.draft.name}, so it cannot be part of it`;
  }

  /** Whether a node can be moved to another playlist. */
  #fits(node, list) {
    const item = this.draft.item(node);
    return list !== this.draft.id && !(item instanceof Playlist && item.contains(list));
  }

  /** Move a node to the end of another playlist. That one is saved at once, unless it has
   * other changes that are not saved. The node is removed here last, so it cannot get lost. */
  async moveTo(list, node) {
    const { draft } = this;
    const title = this.label(node);
    let other = null;
    let clean = false;
    try {
      other = await Draft.open(list);
      clean = !other.dirty;
      other.insert({ how: "before", id: END }, [draft.graph.nodes[node]]);
      if (clean) await other.save();
      else other.keep();
    } catch (e) {
      if (clean) other.abandon();
      return toast(`Not moved: ${e.message}.`);
    }
    if (draft.graph.has(node)) draft.change(draft.graph.remove(node));
    if (this.draft === draft) {
      this.#selected = null;
      this.#settle();
      this.draw();
    } else {
      draft.keep();
    }
    if (clean) this.dispatchEvent(new Event("saved"));
    toast(clean ? `${title} is at the end of ${other.name} now. Save ${draft.name} too, or it stays in both.`
      : `${title} is at the end of ${other.name} now. That one has other unsaved changes, so save both.`);
  }

  /** Add items after the selected one, or into the branch that is being made. */
  #add(refs) {
    if (!this.draft) return toast("Open a playlist first, under Playlists.");
    if (this.#linking) return this.insert({ how: "branch", id: this.#linking }, refs);
    const after = this.draft.graph.has(this.#selected) ? this.#selected : null;
    const where = after ? `after ${this.label(after)}` : "at the end";
    const size = this.draft.graph.size;
    this.insert(after ? { how: "after", id: after } : { how: "before", id: END }, refs);
    if (this.draft.graph.size === size) return;
    if (refs.length > 1) return toast(`${count(refs.length, "track")} added ${where}.`);
    const times = Object.values(this.draft.graph.nodes).filter((ref) => ref === refs[0]).length;
    const again = times > 1 ? ` It is in this playlist ${times === 2 ? "twice" : `${times} times`} now.` : "";
    toast(`${this.label(this.#selected)} added ${where}.${again}`);
  }

  #remove(id) {
    const name = this.label(id);
    const { size } = this.draft.graph;
    this.#selected = null;
    this.attempt((graph) => graph.remove(id));
    if (this.draft.graph.size < size) toast(`${name} removed from this playlist. Undo brings it back.`);
  }

  select(id) {
    this.#selected = id;
    this.draw();
  }

  /** Select a node and scroll to it. */
  goTo(id) {
    this.select(id);
    this.#view.center(id);
  }

  /** A click on a node. */
  activate(id) {
    if (this.draft.item(id)?.opens) this.#open(() => this.#enter(id));
    else this.select(id);
  }

  async #open(action) {
    try {
      await action();
    } catch (e) {
      toast(`The playlist could not be opened (${e.message}).`);
    }
  }

  /** Start a branch by two clicks, which also works without dragging. */
  chooseLink(from) {
    this.#settle();
    this.#linking = from;
    this.draw();
    toast(`New branch after ${this.label(from)}: choose a track with +, or click the track of the playlist it leads to. Esc cancels.`, true);
  }

  /** Move the end of a branch by two clicks. */
  chooseEnd(edge) {
    this.#settle();
    this.#ending = edge;
    this.draw();
    toast("Click the track at which the branch is to end. Esc cancels.", true);
  }

  // Drawing

  draw() {
    const { draft } = this;
    if (this.#drawn !== (draft?.graph ?? null)) {
      this.#drawn = draft?.graph ?? null;
      this.dispatchEvent(new Event("edited"));
    }
    if (!draft) return;
    this.#view.draw(draft, {
      selected: this.#selected,
      found: this.#search.find(draft),
      ...this.#checks.find(draft),
      playing: this.#onAir.node,
      path: this.#path,
      from: this.#linking ?? this.#ending?.s,
      linking: this.#linking !== null,
      ending: this.#ending,
      factoring: this.#factor.edge,
    });
    this.#factor.draw(this.#view);
    $("#stats").textContent = this.#path ? this.#round() : this.#summary();
    $("#undo").disabled = !draft.canUndo;
    $("#redo").disabled = !draft.canRedo;
    // Without a branch every round is the same.
    const { edges } = draft.graph;
    $("#roll").hidden = new Set(edges.map((e) => e.s)).size === edges.length;
    $("#unroll").hidden = !this.#path;
    $("#save").disabled = !draft.dirty;
    $("#rename").textContent = draft.name;
    this.#drawTrail();
  }

  #drawTrail() {
    $("#trail").hidden = !this.#trail.length;
    $("#trail").replaceChildren(...this.#trail.flatMap(({ id, name }, depth) => {
      const kept = Draft.isKept(id);
      const back = el("button", { type: "button", title: kept ? "Back, not saved yet" : "Back" }, `${kept ? "• " : ""}${name}`);
      back.onclick = () => this.#open(() => this.#leave(depth));
      return [back, " › "];
    }));
  }

  #lengthOf = (id) => (this.draft.item(id) ?? NONE).length;

  #round() {
    const seconds = this.#path.reduce((sum, id) => sum + this.#lengthOf(id).average, 0);
    return `Simulated round: ${this.#path.length - 2} of ${this.draft.graph.size} · duration ${duration(seconds)}`;
  }

  #summary() {
    const { graph, partOf } = this.draft;
    if (!graph.size) return "Empty. Drag tracks or albums from the library here, or use their + button.";
    const items = Object.keys(graph.nodes).map((id) => this.draft.item(id));
    const lists = items.filter((item) => item instanceof Playlist).length;
    const number = [items.length - lists ? count(items.length - lists, "track") : null, lists ? count(lists, "playlist") : null];
    const { shortest, average, longest } = graph.length(this.#lengthOf);
    const [from, to] = [duration(shortest), duration(longest)];
    const time = from === to ? `duration ${from}` : `average duration ${duration(average)} (${from} to ${to})`;
    const others = partOf.filter((name) => name !== this.#trail.at(-1)?.name);
    return [...number, time, others.length ? `also part of ${others.join(", ")}` : null].filter(Boolean).join(" · ");
  }

  // Pointer, buttons and keys

  /** What a press of the pointer starts to drag. */
  #begin(event) {
    if (!this.draft || event.target.closest("input, button:not(.name), .switch, select, #factor, summary")) return null;
    const touch = event.pointerType === "touch";
    if (!event.target.closest("#graph")) {
      // A finger scrolls the page there; it can use the + button instead.
      return touch || !this.visible ? null : this.#outside(event.target);
    }
    const id = event.target.closest("[data-id]")?.dataset.id;
    if (this.#choose(id)) return null;
    const join = event.target.closest(".join");
    if (join) {
      const { s, t } = join.dataset;
      return new Ending(`Branch after ${this.label(s)}`, { s, t });
    }
    const fork = event.target.closest("[data-fork]")?.dataset.fork;
    if (fork) return new Linking(`After ${this.label(fork)}`, fork);
    if (id && id !== START && id !== END) {
      if (touch && !event.target.closest(".cover")) return new Tapping(id);
      return new Moving(this.label(id), id, this.draft.graph, (list) => this.#fits(id, list));
    }
    if (this.#selected) this.select(null);
    return null;
  }

  #outside(element) {
    const { ref } = element.closest("[data-ref]")?.dataset ?? {};
    if (ref) {
      const item = find(ref);
      const refusal = this.#refusal(item);
      return refusal ? new Refused(item.title, refusal) : new Adding(item.title, () => [ref]);
    }
    const { album } = element.closest("[data-album]")?.dataset ?? {};
    return album ? new Adding("The whole album", () => this.#albumRefs(album)) : null;
  }

  /** The second click of chooseLink() and chooseEnd(). Return whether it was one. */
  #choose(id) {
    if (this.#factor.edge) {
      this.#factor.close();
      this.draw();
    }
    const [from, edge] = [this.#linking, this.#ending];
    if (!from && !edge) return false;
    this.#settle();
    if (from && id && id !== from) this.attempt((graph) => graph.connect(from, id));
    else if (edge && id && id !== edge.t) this.attempt((graph) => graph.redirect(edge.s, edge.t, id));
    else this.draw();
    return true;
  }

  async #albumRefs(id) {
    try {
      return tracksOf(await get(`/api/albums/${encodeURIComponent(id)}`)).map(remember);
    } catch (e) {
      toast(`The album could not be loaded (${e.message}).`);
      return [];
    }
  }

  #buttons() {
    $("#undo").onclick = () => this.#step("undo");
    $("#redo").onclick = () => this.#step("redo");
    $("#save").onclick = () => this.save();
    $("#keep").onclick = () => this.save((draft) => draft.overwrite());
    $("#discard").onclick = () => {
      const { id } = this.draft;
      this.draft.abandon();
      this.draft = null; // or open() would keep it
      this.#open(() => this.open(id, this.#trail));
    };
    $("#desk-close").onclick = () => {
      this.#keep();
      const { dirty } = this.draft;
      this.#close();
      if (dirty) toast("The unsaved changes are kept in this browser.");
    };
    const field = $("#desk-name");
    let before = "";
    const rename = (name) => {
      this.draft.rename(name);
      this.draw();
    };
    $("#rename").onclick = () => {
      before = this.draft.name;
      this.#naming(true);
    };
    field.oninput = () => rename(field.value);
    field.onkeydown = (event) => {
      if (event.key === "Escape") rename(before);
      if (event.key === "Escape" || event.key === "Enter") this.#naming(false);
    };
    field.onblur = () => {
      if (this.draft && !this.draft.name.trim()) rename(before);
      this.#naming(false);
    };
    $("#roll").onclick = () => {
      this.#settle();
      this.#path = this.draft.graph.walk();
      this.draw();
    };
    $("#unroll").onclick = () => {
      this.#path = null;
      this.draw();
    };
  }

  /** Show the field for the name instead of the name. */
  #naming(on) {
    $("#desk-title").hidden = on;
    $("#desk-name").hidden = !on;
    if (!on) return;
    $("#desk-name").value = this.draft.name;
    $("#desk-name").select();
  }

  #step(way) {
    this.draft[way]();
    this.#settle();
    this.draw();
  }

  async #click(event) {
    const circle = event.target.closest(".pie, .share");
    if (circle) {
      this.#factor.toggle({ s: circle.dataset.s, t: circle.dataset.t });
      return this.draw();
    }
    const { dataset } = event.target.closest("[data-add], [data-add-album], [data-remove]") ?? {};
    if (!dataset) return;
    if (dataset.remove) this.#remove(dataset.remove);
    else this.#add(dataset.add ? [dataset.add] : await this.#albumRefs(dataset.addAlbum));
  }

  #key(event) {
    if (!this.visible) return;
    const command = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    const typing = event.target.matches("input, select");
    if (command && key === "s") {
      if (this.draft.dirty) this.save();
    } else if (command && key === "f" && !event.shiftKey && !this.#search.active && this.draft.graph.size) {
      this.#search.start(); // pressed again in the field, the browser opens its own search
    } else if (event.key === "Escape" && (this.#linking || this.#ending || this.#factor.edge)) {
      this.#settle();
      this.draw();
    } else if (typing) {
      return;
    } else if (command && key === "z") {
      this.#step(event.shiftKey ? "redo" : "undo");
    } else if (["Delete", "Backspace"].includes(event.key) && this.draft.graph.has(this.#selected)) {
      this.#remove(this.#selected);
    } else {
      return;
    }
    event.preventDefault();
  }
}

export const desk = new Desk();
