// Whether the playlist on the desk is on air, and which of its nodes is played now.

import { $, get } from "../common.js";
import { OnAirSwitch, air } from "../on-air-switch.js";

const POLL = 10_000;

export class OnAir {
  node = null;
  #desk;
  #switch;
  #timer = null;

  constructor(desk) {
    this.#desk = desk;
    // What is on the desk goes on air, not an older version.
    this.#switch = new OnAirSwitch(async () => !desk.draft.dirty || await desk.save());
    $("#air").append(this.#switch.element);
    air.addEventListener("change", () => this.watch());
  }

  async watch() {
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => this.watch(), POLL);
    const { draft } = this.#desk;
    if (!draft) return;
    let channels;
    try {
      channels = await get("/api/channels");
    } catch {
      return;
    }
    if (this.#desk.draft !== draft) return;
    this.#switch.show({ id: draft.id, name: draft.name, on: channels.some((c) => c.playlist === draft.id) });
    const places = channels.flatMap((c) => c.now?.places ?? []);
    const node = places.find((p) => p.playlist === draft.id)?.node ?? null;
    if (node === this.node) return;
    this.node = node;
    if (!this.#desk.busy) this.#desk.draw();
  }
}
