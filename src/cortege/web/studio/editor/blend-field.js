// How early the next track begins in the open playlist. Like the picture, it is not a part of
// the draft: it is changed at once, and undo does not affect it.

import { $, send, toast } from "../common.js";
import { inTurn } from "./in-turn.js";

export class BlendField {
  #desk;
  #field = $("#blend");

  constructor(desk) {
    this.#desk = desk;
    this.#field.onchange = () => this.#set(this.#field.value);
  }

  draw() {
    this.#field.value = this.#desk.draft.blend;
  }

  async #set(blend) {
    const { draft } = this.#desk;
    const before = draft.blend;
    draft.blend = blend;
    this.#desk.draw(); // the ▶▶ buttons play it that way now
    try {
      await inTurn(() => send("PUT", `/api/playlists/${draft.id}/blend`, { blend }));
    } catch (e) {
      draft.blend = before;
      this.#desk.draw();
      toast(`Not changed: ${e.message}.`);
    }
  }
}
