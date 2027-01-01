// The notes on the open playlist: what it is for, what belongs in it and what does not. A
// button opens them. They are not a part of the draft: they are saved on their own, and undo
// does not affect them.

import { $, get, send, toast } from "../common.js";

export class NotesField {
  #desk;
  #button = $("#edit-notes");
  #dialog = $("#notes");
  #field = $("#notes-text");
  #draft = null; // the playlist they are for
  #before = ""; // as stored when they were read
  #opened = ""; // the same as the field has it

  constructor(desk) {
    this.#desk = desk;
    this.#button.onclick = () => this.#open().catch((e) => toast(`The notes could not be loaded (${e.message}).`));
    $("#notes-cancel").onclick = () => this.#dialog.close();
    $("#notes form").onsubmit = (event) => {
      event.preventDefault();
      this.#save();
    };
    // The Esc key must not drop what was written.
    this.#dialog.oncancel = (event) => {
      if (this.#field.value === this.#opened) return;
      event.preventDefault();
      this.#say("The notes are not saved yet. Press Cancel to drop the changes.");
    };
    // The keys of the editor are for the tracks.
    this.#dialog.onkeydown = (event) => {
      event.stopPropagation();
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "s") return;
      event.preventDefault();
      if (!$("#notes-save").disabled) this.#save();
    };
  }

  draw() {
    const written = Boolean(this.#desk.draft.notes);
    this.#button.classList.toggle("written", written);
    this.#button.title = written ? "What belongs in this playlist" : "Write down what belongs in this playlist";
  }

  async #open() {
    const { draft } = this.#desk;
    const { notes } = await get(`/api/playlists/${draft.id}`); // an AI may have changed them
    if (this.#desk.draft !== draft) return;
    this.#draft = draft;
    this.#read(notes);
    $("#notes-title").textContent = `Notes on ${draft.name}`;
    this.#field.value = notes;
    this.#opened = this.#field.value;
    $("#notes-other").hidden = true;
    $("#notes-save").textContent = "Save";
    this.#say("");
    this.#dialog.showModal();
  }

  #read(notes) {
    this.#before = this.#draft.notes = notes;
    this.#desk.draw();
  }

  async #save() {
    const save = $("#notes-save");
    save.disabled = true;
    this.#say("");
    try {
      const { notes } = await send("PUT", `/api/playlists/${this.#draft.id}/notes`, { notes: this.#field.value, before: this.#before });
      this.#read(notes);
      this.#dialog.close();
      toast("Notes saved.");
    } catch (e) {
      if (e.status === 409) await this.#compare();
      else this.#say(`Not saved: ${e.message}.`);
    } finally {
      save.disabled = false;
    }
  }

  /** Show what somebody else has written in the meantime. */
  async #compare() {
    try {
      const { notes } = await get(`/api/playlists/${this.#draft.id}`);
      this.#read(notes);
      $("#notes-other p").textContent = notes || "(nothing)";
      $("#notes-other").hidden = false;
      $("#notes-save").textContent = "Save mine over it";
    } catch (e) {
      this.#say(`Not saved: ${e.message}.`);
    }
  }

  #say(text) {
    $("#notes-problem").textContent = text;
  }
}
