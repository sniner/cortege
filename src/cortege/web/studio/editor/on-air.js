// Which channels play the playlist on the desk, and which of its nodes is on air.

import { $, get, send, toast } from "../common.js";

const POLL = 10_000;

export class OnAir {
  node = null;
  #desk;
  #channels = [];
  #timer = null;

  constructor(desk) {
    this.#desk = desk;
    $("#air").onchange = (event) => this.#put(event.target);
  }

  async watch() {
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => this.watch(), POLL);
    const { draft } = this.#desk;
    if (!draft) return;
    try {
      this.#channels = await get("/api/channels");
    } catch {
      return;
    }
    if (this.#desk.draft !== draft) return;
    const mine = this.#channels.filter((c) => c.parts.includes(draft.id));
    $("#air").replaceChildren(
      new Option(mine.length ? `On air: ${mine.map((c) => c.name).join(", ")}` : "Put on air …", ""),
      ...this.#channels.filter((c) => c.playlist !== draft.id).map((c) => new Option(`Play on ${c.name}`, c.id)),
      new Option("New channel with this name", "+"));
    const places = mine.flatMap((c) => c.now?.places ?? []);
    const node = places.find((p) => p.playlist === draft.id)?.node ?? null;
    if (node === this.node) return;
    this.node = node;
    if (!this.#desk.busy) this.#desk.draw();
  }

  async #put(select) {
    const { value } = select;
    select.value = "";
    const { id: playlist, name, dirty } = this.#desk.draft;
    const channel = this.#channels.find((c) => c.id === value);
    try {
      if (channel) await send("PUT", `/api/channels/${channel.id}`, { name: channel.name, playlist });
      else await send("POST", "/api/channels", { name, playlist });
      toast(dirty ? "On air with the version that was saved last." : "On air.");
    } catch (e) {
      toast(`Not changed: ${e.message}.`);
    }
    this.watch();
  }
}
