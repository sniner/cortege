// A playlist while it is being edited. Changes are kept in the browser until they are saved,
// because a channel that plays the playlist takes over the saved version at once.

import { get, send } from "../common.js";
import { Playlist, Track, amounts, find, remember } from "../items.js";
import { Graph } from "./graph.js";

const UNDO = 100;
const place = (id) => `draft-${id}`;
const newId = () => [...crypto.getRandomValues(new Uint8Array(6))].map((b) => b.toString(16).padStart(2, "0")).join("");

export class Draft {
  #undo = [];
  #redo = [];
  #saved; // the content as stored by the service
  #timer = null;

  static async open(id) {
    const detail = await get(`/api/playlists/${id}`);
    const kept = Draft.#kept(id);
    // The service knows best, so what it says comes last.
    for (const data of kept?.tracks ?? []) remember(new Track(data));
    // The playlists in the kept version may have been changed since.
    for (const data of kept ? await get("/api/playlists") : []) remember(new Playlist(data));
    for (const data of Object.values(detail.tracks)) remember(new Track(data));
    for (const data of detail.playlists) remember(new Playlist(data));
    return new Draft(detail, kept);
  }

  constructor(detail, kept) {
    const graph = new Graph(
      Object.fromEntries(detail.nodes.map((n) => [n.id, n.playlist == null ? n.track : Playlist.ref(n.playlist)])),
      detail.edges.map((e) => ({ s: e.source, t: e.target, w: e.weight })));
    this.id = detail.id;
    this.partOf = detail.part_of;
    this.name = detail.name;
    this.icon = detail.icon;
    this.covers = detail.covers; // of the stored version
    this.blend = this.storedBlend = detail.blend;
    this.notes = detail.notes;
    this.changed = detail.changed; // names the stored version this one was made from
    this.graph = graph;
    this.#saved = this.#content();
    if (!kept) return;
    this.name = kept.name;
    this.changed = kept.changed;
    this.graph = new Graph(kept.graph.nodes, kept.graph.edges);
  }

  /** Whether the playlist was changed elsewhere since this version was made from it. */
  isOutdated = async () => (await get(`/api/playlists/${this.id}`)).changed !== this.changed;

  #content = () => JSON.stringify([this.name, this.graph.nodes, this.graph.edges]);
  get dirty() {
    return this.#content() !== this.#saved;
  }
  get canUndo() {
    return this.#undo.length > 0;
  }
  get canRedo() {
    return this.#redo.length > 0;
  }

  item = (id) => find(this.graph.nodes[id]);

  /** What some nodes (a set of ids) are called in a message: the title, or how many. */
  title(ids) {
    const items = [...ids].map(this.item);
    return items.length === 1 ? items[0]?.title ?? "Unknown track" : amounts(items).join(" and ");
  }

  /** Go on with another graph. before is the one that undo() returns to. */
  change(graph, before = this.graph) {
    this.#undo = [...this.#undo.slice(1 - UNDO), before];
    this.#redo = [];
    this.graph = graph;
    this.#keepSoon();
  }

  rename(name) {
    this.name = name;
    this.#keepSoon();
  }

  /** Put another graph to a place. Its nodes get new ids, which are returned in the order
   * of the rows. */
  insert(place, part) {
    const added = part.renamed(newId);
    this.change(this.graph.insert(place, added));
    return added.layout().order.filter(added.has);
  }

  undo = () => this.#step(this.#undo, this.#redo);
  redo = () => this.#step(this.#redo, this.#undo);

  #step(from, to) {
    if (!from.length) return;
    to.push(this.graph);
    this.graph = from.pop();
    this.#keepSoon();
  }

  /** To be called in turn. The error has the status 409 if the playlist was changed elsewhere. */
  async save() {
    const { name, graph, changed } = this;
    const detail = await send("PUT", `/api/playlists/${this.id}`, {
      name,
      changed,
      nodes: Object.entries(graph.nodes).map(([id, ref]) => {
        const playlist = Playlist.id(ref);
        return playlist === null ? { id, track: ref } : { id, playlist };
      }),
      edges: graph.edges.map((e) => ({ source: e.s, target: e.t, weight: e.w })),
    });
    this.changed = detail.changed;
    this.covers = detail.covers;
    // It may have been edited in the meantime.
    if (this.name === name) this.name = detail.name;
    this.#saved = JSON.stringify([detail.name, graph.nodes, graph.edges]);
    this.keep();
  }

  /** Save this version although the playlist was changed elsewhere. */
  async overwrite() {
    this.changed = (await get(`/api/playlists/${this.id}`)).changed;
    await this.save();
  }

  // The unsaved version in the browser

  #keepSoon() {
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => this.keep(), 300);
  }

  keep() {
    clearTimeout(this.#timer);
    if (!this.dirty) return Draft.drop(this.id);
    const { name, changed, graph } = this;
    const items = [...new Set(Object.values(graph.nodes))].map(find);
    const tracks = items.filter((i) => i instanceof Track).map((i) => i.data);
    const { nodes, edges } = graph;
    localStorage.setItem(place(this.id), JSON.stringify({ name, changed, graph: { nodes, edges }, tracks }));
  }

  /** Do not keep this version any more. */
  abandon() {
    clearTimeout(this.#timer);
    Draft.drop(this.id);
  }

  static drop = (id) => localStorage.removeItem(place(id));
  static isKept = (id) => localStorage.getItem(place(id)) !== null;

  static #kept(id) {
    try {
      return JSON.parse(localStorage.getItem(place(id)));
    } catch {
      return Draft.drop(id) ?? null;
    }
  }
}
