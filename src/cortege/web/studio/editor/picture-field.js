// The picture of the open playlist, beside its name. A click on it chooses another one. It is
// not a part of the draft: it is changed at once, and undo does not affect it.

import { $, choose, el, picture, reason, request, toast } from "../common.js";
import { pictureFile } from "./picture-file.js";

export class PictureField {
  #desk;
  #drawn = "";

  constructor(desk) {
    this.#desk = desk;
  }

  draw() {
    const { name, icon, covers } = this.#desk.draft;
    const state = JSON.stringify([name, icon, covers]);
    if (state === this.#drawn) return;
    this.#drawn = state;
    const change = el("button", { type: "button", class: "choose", title: "Choose a picture", "aria-label": `Choose a picture for ${name}` },
      picture({ name, icon, covers }));
    change.onclick = () => choose("image/*", async (file) => this.#send("PUT", await pictureFile(file)));
    const text = "Remove this picture and show the covers";
    const remove = icon ? el("button", { type: "button", class: "remove", title: text, "aria-label": text }, "×") : null;
    if (remove) remove.onclick = () => this.#send("DELETE");
    $("#desk-picture").replaceChildren(...[change, remove].filter(Boolean));
  }

  async #send(method, body) {
    const { draft } = this.#desk;
    try {
      const response = await request(`/api/playlists/${draft.id}/icon`, { method, body });
      const answer = await response.json().catch(() => ({})); // DELETE has none
      if (!response.ok) throw new Error(reason(answer) ?? `error ${response.status}`);
      draft.icon = answer.icon ?? null;
    } catch (e) {
      return toast(`Not changed: ${e.message}.`);
    }
    this.#desk.draw();
    this.#desk.dispatchEvent(new Event("saved"));
  }
}
