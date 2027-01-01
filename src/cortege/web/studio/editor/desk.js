// The desk: the playlist being edited, beside the library. It connects the draft, its
// drawing, dragging and the buttons.

import { $, count, el, get, toast } from "../common.js";
import { Playlist, find, remember, tracksOf } from "../items.js";
import { BlendField } from "./blend-field.js";
import { Checks } from "./checks.js";
import { Draft } from "./draft.js";
import { Adding, DragControl, Ending, Linking, Moving, Refused, Tapping } from "./drag.js";
import { FactorPanel } from "./factor.js";
import { END, Graph, START } from "./graph.js";
import { inTurn } from "./in-turn.js";
import { moveTo } from "./move.js";
import { NameField } from "./name-field.js";
import { NotesField } from "./notes-field.js";
import { OnAir } from "./on-air.js";
import { PictureField } from "./picture-field.js";
import { Search } from "./search.js";
import { Selection } from "./selection.js";
import { range, round, summary } from "./summary.js";
import { GraphView } from "./view.js";

const PLACE = "desk"; // in the storage of the browser
const DOUBLE = 500; // milliseconds from one click to the next

/** Tells "changed" when another playlist is opened or none, "edited" when the open one has
 * other content, and "saved" when a playlist or its picture has been stored. */
class Desk extends EventTarget {
  draft = null;
  #drawn = null; // the graph as last seen
  #trail = []; // the playlists this one was opened from: { id, name, node }, node only if known
  #view = new GraphView($("#graph"), $("#overview"));
  #factor = new FactorPanel(this);
  #drag = new DragControl(this, this.#view, (event) => this.#begin(event));
  #onAir = new OnAir(this);
  #search = new Search(this);
  #checks = new Checks(this);
  #name = new NameField(this);
  #picture = new PictureField(this);
  #blend = new BlendField(this);
  #notes = new NotesField(this);
  #selection = new Selection();
  #path = null; // a round chosen by chance
  #linking = null; // the node after which a new branch is to start
  #ending = null; // the edge of the branch whose end is being moved
  #clicked = { id: null, time: 0 }; // the last plain click on a node

  constructor() {
    super();
    this.#buttons();
    document.addEventListener("click", (event) => this.#click(event));
    document.addEventListener("keydown", (event) => this.#key(event));
    document.addEventListener("dragstart", (event) => {
      if (this.visible && event.target.closest?.("[data-ref], [data-album], #graph")) event.preventDefault();
    });
    // The keys that scroll go to what has the focus.
    $("#playlist-view").addEventListener("click", (event) => {
      if (event.detail && !event.target.closest("#factor")) $("#graph").focus({ preventScroll: true });
    });
    // On Android, a long press would open the menu of the browser as well.
    $("#rows").addEventListener("contextmenu", (event) => {
      if (event.pointerType === "touch") event.preventDefault();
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
  /** The id of the node that was selected last, or null. */
  get selected() {
    return this.#selection.last;
  }
  get busy() {
    return this.#drag.active || this.#factor.edge !== null;
  }

  // Opening and closing

  open(id, trail = []) {
    return inTurn(() => this.#load(id, trail));
  }

  async #load(id, trail) {
    this.#keep();
    const draft = await Draft.open(id);
    this.draft = draft;
    this.#trail = trail;
    this.#selection.set([]);
    this.#search.clear();
    this.#settle();
    localStorage.setItem(PLACE, JSON.stringify({ id, trail }));
    this.#name.edit(false);
    $("#conflict").hidden = !(draft.dirty && await draft.isOutdated());
    this.#show();
    this.draw();
    this.#view.toTop();
    this.#onAir.watch();
    this.dispatchEvent(new Event("changed"));
  }

  /** Read the open playlist again. Unsaved changes stay. */
  async reload() {
    if (this.draft) await this.open(this.draft.id, this.#trail);
  }

  /** Open a playlist that is in this one. */
  async #enter(node) {
    const { id, name } = this.draft;
    await this.open(Playlist.id(this.draft.graph.nodes[node]), [...this.#trail, { id, name, node }]);
  }

  /** Show a place, which may be in a playlist within others: { playlist, node } for each of
   * them, the outer one first. In an unsaved version a node can be missing, then the way
   * ends there. */
  async follow(places) {
    const { playlist, node } = places.at(-1);
    if (this.root !== places[0].playlist || this.draft.id !== playlist) {
      await this.open(places[0].playlist);
      for (const [i, inner] of places.slice(1).entries()) {
        const at = places[i].node;
        if (this.draft.graph.nodes[at] !== Playlist.ref(inner.playlist)) return this.#view.center(at);
        await this.#enter(at);
      }
    }
    this.#view.center(node);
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
      const node = places[(places.indexOf(this.selected) + 1) % places.length];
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
      await inTurn(() => store(draft));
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

  /** Load references and pass them to use(refs), unless the playlist they are for has been
   * closed in the meantime. */
  async whenLoaded(load, use) {
    const { draft } = this;
    const refs = await load();
    if (this.draft === draft) use(refs);
    else toast("Nothing was added, because the playlist is no longer open.");
  }

  insert(place, refs) {
    if (!refs.length) return toast("There is no track that can be added.");
    const refused = refs.map(find).find((item) => this.#refusal(item));
    if (refused) return toast(`${refused.title} ${this.#refusal(refused)}.`);
    try {
      this.#selection.set(this.draft.insert(place, Graph.chain(refs)).slice(-1));
    } catch (e) {
      return toast(e.message);
    }
    this.#settle();
    this.draw();
    this.reveal();
  }

  /** Why an item cannot be part of this playlist, or null if it can. */
  #refusal(item) {
    if (!(item instanceof Playlist) || !item.contains(this.draft.id)) return null;
    return item.data.id === this.draft.id ? "cannot be part of itself" : `contains ${this.draft.name}, so it cannot be part of it`;
  }

  /** Move nodes (a set of ids) to the end of another playlist. */
  async moveTo(list, ids) {
    const { draft } = this;
    const title = draft.title(ids);
    let target;
    try {
      target = await moveTo(draft, ids, list);
    } catch (e) {
      return toast(`Not moved: ${e.message}.`);
    }
    if (this.draft === draft) {
      this.#settle();
      this.draw();
    }
    if (target.saved) this.dispatchEvent(new Event("saved"));
    const [are, stay] = ids.size > 1 ? ["are", "they stay"] : ["is", "it stays"];
    toast(`${title} ${are} at the end of ${target.name} now. ${target.saved ? `Save ${draft.name} too, or ${stay} in both.`
      : "That one has other unsaved changes, so save both."}`);
  }

  /** Add items after the selected one, or into the branch that is being made. */
  #add(refs) {
    if (!this.draft) return toast("Open a playlist first, under Playlists.");
    if (this.#linking) return this.insert({ how: "branch", id: this.#linking }, refs);
    const after = this.selected;
    const where = after ? `after ${this.label(after)}` : "at the end";
    const size = this.draft.graph.size;
    this.insert(after ? { how: "after", id: after } : { how: "before", id: END }, refs);
    if (this.draft.graph.size === size) return;
    if (refs.length > 1) return toast(`${count(refs.length, "track")} added ${where}.`);
    const times = Object.values(this.draft.graph.nodes).filter((ref) => ref === refs[0]).length;
    const again = times > 1 ? ` It is in this playlist ${times === 2 ? "twice" : `${times} times`} now.` : "";
    toast(`${this.label(this.selected)} added ${where}.${again}`);
  }

  #remove(ids) {
    const title = this.draft.title(ids);
    this.attempt((graph) => graph.without(ids));
    toast(`${title} removed from this playlist. Undo brings ${ids.size > 1 ? "them" : "it"} back.`);
  }

  select(ids) {
    this.#selection.set(ids);
    this.draw();
  }

  /** Scroll as far as needed to see the node that was selected last. */
  reveal() {
    if (this.selected) this.#view.reveal(this.selected);
  }

  /** Select a node and scroll to it. */
  goTo(id) {
    this.select([id]);
    this.#view.center(id);
  }

  /** A click on a node; how is that of Selection.choose(). */
  #activate(id, how) {
    if (how === "only" && this.draft.item(id)?.opens) return this.#open(() => this.#enter(id));
    const { graph } = this.draft;
    this.#selection.choose(id, how, graph.layout().order.filter(graph.has));
    this.draw();
  }

  /** Whether this click makes a double-click. The browser cannot tell: every click draws the
   * rows anew, so the two are on different elements. */
  #isSecond(id, how) {
    const last = this.#clicked;
    const time = performance.now();
    const second = how === "only" && last.id === id && time - last.time < DOUBLE;
    this.#clicked = { id: how === "only" && !second ? id : null, time };
    return second;
  }

  /** The address of the album of a track, or null if the library is not open beside the
   * playlist. */
  #albumPage(id) {
    return $("#list").hidden && $("#album").hidden ? null : this.draft.item(id)?.page ?? null;
  }

  #showAlbum(id) {
    const page = this.#albumPage(id);
    if (!page) return;
    this.select([id]);
    location.hash = page;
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
    this.#selection.prune(draft.graph);
    this.#view.draw(draft, {
      selected: this.#selection.ids,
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
    // As high as before, so that "Simulate" stays below the pointer.
    $("#stats").style.minHeight = this.#path ? $("#stats").style.minHeight || `${$("#stats").getBoundingClientRect().height}px` : "";
    $("#stats").textContent = this.#path ? round(draft, this.#path) : summary(draft, this.#trail.at(-1)?.name);
    $("#stats").title = this.#path ? "" : range(draft);
    $("#undo").disabled = !draft.canUndo;
    $("#redo").disabled = !draft.canRedo;
    // Without a branch every round is the same.
    const { edges } = draft.graph;
    $("#roll").hidden = new Set(edges.map((e) => e.s)).size === edges.length;
    $("#unroll").hidden = !this.#path;
    $("#save").disabled = !draft.dirty;
    this.#name.draw();
    this.#picture.draw();
    this.#blend.draw();
    this.#notes.draw();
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
    const how = event.shiftKey ? "range" : event.metaKey || event.ctrlKey ? "toggle" : "only";
    if (this.draft.graph.has(id)) {
      const click = () => {
        this.#activate(id, how);
        if (!touch && this.#isSecond(id, how)) this.#showAlbum(id);
      };
      if (touch && !event.target.closest(".cover")) {
        return new Tapping(click, this.#albumPage(id) && (() => this.#showAlbum(id)));
      }
      return new Moving(this.draft, this.#selection.has(id) ? this.#selection.ids : new Set([id]), click);
    }
    if (this.#selection.size && how === "only") this.select([]);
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

  #step(way) {
    this.draft[way]();
    this.#settle();
    this.draw();
  }

  #click(event) {
    const circle = event.target.closest(".pie, .share");
    if (circle) {
      this.#factor.toggle({ s: circle.dataset.s, t: circle.dataset.t });
      return this.draw();
    }
    const { dataset } = event.target.closest("[data-add], [data-add-album], [data-remove]") ?? {};
    if (!dataset) return;
    if (dataset.remove) this.#remove(new Set([dataset.remove]));
    else if (dataset.add) this.#add([dataset.add]);
    else this.whenLoaded(() => this.#albumRefs(dataset.addAlbum), (refs) => this.#add(refs));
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
    } else if (["Delete", "Backspace"].includes(event.key) && this.#selection.size) {
      this.#remove(this.#selection.ids);
    } else if (event.key === "Escape" && this.#selection.size) {
      this.select([]);
    } else {
      return;
    }
    event.preventDefault();
  }
}

export const desk = new Desk();
