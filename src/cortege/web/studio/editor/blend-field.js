// How early the next track begins in the open playlist. Like the picture, it is not a part of
// the draft: it is changed at once, and undo does not affect it.

import { $, send, toast } from "../common.js";
import { inTurn } from "./in-turn.js";

export class BlendField {
  #desk;
  #field = $("#blend");
  #latest = null; // stands for the last choice, others may still be on their way

  constructor(desk) {
    this.#desk = desk;
    this.#field.onchange = () => this.#set(this.#field.value);
  }

  draw() {
    this.#field.value = this.#desk.draft.blend;
  }

  async #set(blend) {
    const { draft } = this.#desk;
    const mine = this.#latest = {};
    draft.blend = blend;
    this.#desk.draw(); // the ▶▶ buttons play it that way now
    try {
      await inTurn(() => send("PUT", `/api/playlists/${draft.id}/blend`, { blend }));
      draft.storedBlend = blend;
    } catch (e) {
      if (mine === this.#latest) {
        draft.blend = draft.storedBlend;
        this.#desk.draw();
      }
      toast(`Not changed: ${e.message}.`);
    }
  }
}
