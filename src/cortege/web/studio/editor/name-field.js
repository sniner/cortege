// The name of the open playlist. A click on it shows a field to change it.

import { $ } from "../common.js";

export class NameField {
  #desk;
  #field = $("#desk-name");
  #before = ""; // the name when the field was opened

  constructor(desk) {
    this.#desk = desk;
    $("#rename").onclick = () => {
      this.#before = desk.draft.name;
      this.edit(true);
    };
    this.#field.oninput = () => this.#rename(this.#field.value);
    this.#field.onkeydown = (event) => {
      if (event.key === "Escape") this.#rename(this.#before);
      if (event.key === "Escape" || event.key === "Enter") this.edit(false);
    };
    this.#field.onblur = () => {
      if (desk.draft && !desk.draft.name.trim()) this.#rename(this.#before);
      this.edit(false);
    };
  }

  #rename(name) {
    this.#desk.draft.rename(name);
    this.#desk.draw();
  }

  /** Show the field instead of the name, or the name again. */
  edit(on) {
    $("#desk-title").hidden = on;
    this.#field.hidden = !on;
    if (!on) return;
    this.#field.value = this.#desk.draft.name;
    this.#field.select();
  }

  draw() {
    $("#rename").textContent = this.#desk.draft.name;
  }
}
